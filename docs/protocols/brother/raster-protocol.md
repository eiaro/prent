# Brother QL raster protocol: commands and job structure

Approved 2026-12-05 (decisions in [findings.md §0](findings.md#0-maintainer-decisions-2026-12-05)). The tags ([M] [D] [H] [T] [U]) and the citation form are defined in
[README.md](README.md#evidence-classes). This is a summary in Prent's words for later
implementation work. It is not a copy of Brother's command reference. Nothing here is verified
on hardware.

Serves: TC-PJ-01 to TC-PJ-07, TC-IM-07, TC-IM-09, TC-IM-13, TC-MD-02; Q-04, Q-06, Q-07, Q-12,
Q-15.

## 1. Job structure (common to all four references)

A raster job is built from four parts [M] (V6 §3.1 p.5–6; QL600 §2.1 p.10–11; QL800 §2.1
p.9–11; QL1100 §2.1 p.9–11):

1. **Initialisation**, once per job: an *invalidate* run of `00` bytes, then *initialise*
   (`1B 40`).
2. **Control codes**, at the start of **every page**: command mode, print information, cut
   options, margin and compression.
3. **Raster data** for the page: one command per raster line.
4. **Print command** at the end of the page: `0C` after every page except the last, and `1A`
   ("print with feeding") after the last page.

For a multi-page job, parts 2–4 repeat for each page [M].

### 1.1 Invalidate length

| Reference | Invalidate bytes [M] | Notes |
|---|---|---|
| V6 | 200 (350 for QL-1050) | Shown in the USB sequential flow charts (§6.1–6.4 p.26–29) as a way to clear jobs left in an error state, and described there as not needed in the normal case. V6 §3.1 lists only `ESC @` as initialisation |
| QL600 | 200 | Part of the initialisation sequence (§2.1 p.10) |
| QL800 | 400 | Part of the initialisation sequence (§2.1 p.9) |
| QL1100 | 350 | Part of the initialisation sequence (§2.1 p.9). The sample description on p.16 gives no count |

Invalidate bytes are ignored by the printer. Sending enough of them, followed by `ESC @`,
returns the printer to the receiving state and clears its buffer. The same method cancels a
transmission stopped part-way [M] (QL800 `NULL` p.26; equivalent text in QL600 and QL1100;
V6 `ESC @` p.19 "also used to cancel printing").

### 1.2 Command overview and applicability

Byte values [M]. "All" means all four references define the command for all their models,
unless a restriction is noted.

| Command | Bytes | Purpose | Applicability [M] |
|---|---|---|---|
| Invalidate | `00` | Skipped by the printer | All |
| Initialise | `1B 40` | Reset mode settings; cancel printing | All |
| Status information request | `1B 69 53` | Request a 32-byte status packet | All |
| Switch command mode | `1B 69 61 n` | Select ESC/P, raster or P-touch Template mode | V6: QL-580N/650TD/1050/1060N only. QL600, QL800, QL1100: all models |
| Automatic status notification | `1B 69 21 n` | `n = 0` notify (default), `1` do not notify | QL800 and QL1100 only |
| Print information | `1B 69 7A n1…n10` | Media and raster-count information for the page (§2) | All |
| Various mode | `1B 69 4D n` | Auto cut (§6) | All. V6: auto cut not on QL-500 |
| Cut every *n* labels | `1B 69 41 n` | *n* = 1–255, default 1 (§6) | V6: restricted (§6). Others: all |
| Expanded mode | `1B 69 4B n` | Cut at end, high resolution, two-colour (§6, §7, §5) | V6: restricted (§6). Others: all |
| Margin (feed) amount | `1B 69 64 n1 n2` | Feed in dots = `n1 + 256·n2` | All |
| Select compression | `4D n` | 0 none, 1 reserved, 2 TIFF/PackBits (§4) | Per model, §4.3 |
| Raster graphics transfer | `67 s n d1…dn` | One raster line (§3) | All |
| Two-colour raster transfer | `77 c n d1…dn` | One colour plane of one raster line (§5) | QL800 only |
| Zero raster graphics | `5A` | One blank raster line | All except QL-800 (QL800 p.35). Newer references: valid only in TIFF compression mode |
| Print | `0C` | End of a page that is not the last | All |
| Print with feeding | `1A` | End of the last page | All |
| Baud rate | `1B 69 42 n1 n2` | Serial speed | V6 (QL-580N/650TD/1050/1060N), QL600. Serial is out of Prent's scope |

Sources: V6 §5 p.19–24; QL600 §3–4 p.25–38; QL800 §3–4 p.25–39; QL1100 §3–4 p.25–40.

**Bit numbering [D].** V6 numbers parameter bits 0–7 (for example "Bit 6 Auto cut"). The newer
references number them **1–8** (for example "7bit: Auto cut"). Their own examples confirm this:
auto cut is sent as `40h` and cut-at-end as `08h` in all four documents [M]. Read this way, a
newer reference's "*k*bit" is mask `1 << (k − 1)`. This interpretation matters only for the
two-colour bit (§5), which no example shows.

### 1.3 Command mode

- `ESC i a 01` switches to raster mode [M]. V6 lists the other modes without readable numeric
  values. The newer references give 0 = ESC/P, 1 = raster and 3 = P-touch Template, and QL600
  adds `FF` = the model's default mode [M].
- Defaults [M]: raster on QL-600 (QL600 p.33). ESC/P on QL-710W/720NW, the QL-800 series and the
  QL-1100 series (QL600 p.33; QL800 p.33; QL1100 p.34). V6 calls raster the default for
  QL-580N/650TD/1050/1060N (p.19). Other V6 models have no mode command [M].
- The selected mode lasts until the printer is switched off [M] (QL800/QL1100/QL600 `ESC i a`).
  The same applies to `ESC i !` [M].
- **QL-600 only:** send `ESC i a FF` after the final print command, to put the printer back in
  its default mode [M] (QL600 §2.1 p.11, §2.2.3 p.15–16).

## 2. Print information command (`ESC i z`)

Ten parameter bytes [M] (V6 p.20; QL600 p.35; QL800 p.36; QL1100 p.37):

| Byte | Meaning |
|---|---|
| n1 | Validity flags: `0x02` media type, `0x04` media width, `0x08` media length, `0x40` print-quality priority, `0x80` printer recovery (V6 calls it "always ON") |
| n2 | Media type: `0Ah` continuous, `0Bh` die-cut |
| n3 | Media width in mm |
| n4 | Media length in mm (die-cut). The continuous-tape examples use 0 |
| n5–n8 | Number of raster lines, 32-bit little-endian (`n5` least significant) |
| n9 | `0` on the first page, `1` on the following pages |
| n10 | `0` |

Behaviour [M]: when the type, width and length flags are set and the loaded media does not
match, the printer returns an error status with error information 2, bit 0 set.

Facts derived from the references' own examples [D]:

- The V6 die-cut 29 × 90 mm example has width 29, length 90 and raster count 991. 991 is that
  label's printable length (models-and-media.md §6.3).
- The QL1100 example for 103 × 164 mm gives a width of **104** (not 103), length 164 and raster
  count 1822, which is the documented printable length. QL1100's status table also reports
  104 for both 103 mm media [M] (p.29). The width byte for 103 mm media is therefore 104.
- The QL600 and QL800 examples are for 102 mm continuous tape, which neither family lists as a
  media (BR-C10, editorial).
- V6 marks `0x80` as "always ON", yet its own example omits it (n1 = `0E`) (BR-C11).
- `0x40` is a priority flag, not a resolution: the 600 dpi mode is `ESC i K` bit 6 (§6). Prent
  sets `0x40` for quality priority and leaves it clear for speed priority, without changing any
  other flag (issue #39, P39-QUAL). On continuous media with printer recovery the official
  drivers send `86h` for speed and `C6h` for quality [B] (blackbox-reference.md §18).

Two-colour pages: a pair of colour-plane commands (`w 01 …` then `w 02 …`) counts as **one**
raster line in n5–n8 [M] (QL800 p.36).

## 3. Raster rows and bit order

### 3.1 `g` command

`67 s n d1…dn` [M]:

- `s` is `00`. V6 additionally defines `FF` as "stop data transmission" (p.24) [M]. The newer
  references define only `00`.
- `n` is the number of data bytes that follow (one byte). **Without compression `n` is the full
  head width in bytes**: 90 for 720-pin heads and 162 for 1296-pin heads [M]. QL600 p.33 says
  104 (BR-C01). With compression, `n` is the compressed length (§4) [M].
- An uncompressed line therefore covers every head pin, margins included. The margin pins are
  sent as 0 [D, from the pin tables and n].

### 3.2 Pixel value and bit order

- A data bit of 1 is a dot that prints ("pixel set to ON"). `Z` fills a line with 0, which is a
  blank line [M] (V6 p.6, p.24; QL800 p.35). So a black pixel is 1 and white is 0 [D].
- Bytes are sent first byte to last byte. The references' figure draws each byte MSB first [M]
  (QL800 §2.3.5 p.22; same figure in QL600 p.22 and QL1100 p.22). Prent reads this as: within
  each byte, the most significant bit is the pixel nearest the "first byte" end of the line
  [D]. Hardware must confirm this (BR-HW01).
- Raster lines are sent in feed order. The figure numbers raster lines 1, 2, 3 … along the feed
  direction [M].

### 3.3 Which end of the head is the first byte? — unresolved

The pin tables give *left-margin*, *print-area* and *right-margin* pin counts (models-and-media
§6.2). Whether the first data byte is at the left-margin end or the right-margin end decides
where the image lands on the tape. No PDF renderer was available, and the text-label positions
in the figures point in two directions:

- In the §2.3.5 raster-line figure (QL600 p.23, QL800 p.23, QL1100 p.23), "First byte" is next
  to the right-margin label, while "0 pin" and the left-margin label are next to "Last byte".
- In the TIFF compression explanation (QL600 p.37, QL800 p.38, QL1100 p.39), "0 pin" is next
  to "First byte", the *offset pins* are at that end and the *unused pins* are at the
  "Last byte" end.

**BR-C03 [U]:** the mapping of first byte to head end, and of "left" and "right" margin to raster
position, is unresolved. **Decision D4-ORI:** it is settled with independently generated
asymmetric hardware test patterns (BR-HW01) before TC-IM-13 alignment is implemented. Neither
direction is assumed here.

**Implementation (issue #23).** The encoder does not pick a direction either: it packs lines
only under an explicitly named hypothesis (`H-LFM` … `H-RLL`: margin at the first byte,
column-0 end, bit order), and the BR-HW01 diagnostic payloads are designed so that one 62 mm
label reveals the column-0 end and the bit order and one narrow-tape label the margin side
([hardware-verification.md](../../hardware-verification.md#br-hw01-raster-orientation-diagnostics)).
Nothing has been printed yet.

A related ambiguity (BR-C12 [U]): the compression explanation says that without compression the
line data is "offset pins plus print-area pins", while the `g` definition fixes `n` at the full
head width. Both cannot be literally true unless "offset" includes all margin pins.

## 4. Compression

### 4.1 Encoding (TIFF / PackBits, mode 2)

Described alike in all four references [M] (V6 p.22–23; QL600 p.36–37; QL800 p.37–38; QL1100
p.38–39). In Prent's words:

- The data is a sequence of runs, each starting with a signed count byte.
- A run of *N* identical bytes is the count byte −(*N* − 1), as an 8-bit two's complement
  value, followed by the byte once.
- *N* differing bytes ("literal" run) are the count byte *N* − 1 (positive), followed by the
  *N* bytes.
- If compressing a line would give more than the head width in bytes (90 or 162), the line is
  sent as one literal run: head-width + 1 bytes (91 or 163).
- Trailing zero bytes must still be encoded. A compressed line always expands to the full head
  width.
- `g`'s `n` is the number of compressed bytes. `Z` (`5A`) is an all-zero line.
- Compression applies only to raster line data [M].

Derived limits [D]: a signed count byte allows runs of 1–128 identical bytes and literal runs of
1–128 bytes. The value −128 (`80h`) is not defined by the references. Prent should not emit it
(BR-Q08). The references' worked example is consistent with these rules (checked by hand, not
reproduced).

The single literal run of head width + 1 bytes fits a 90-byte line (count byte 89). A 162-byte
line cannot be one literal run: its count byte, 161, would read as a repeat run (BR-C27) [D].

**Implementation (issue #33, P33-CMP).** `compression.py` encodes each full-head line on its
own: three or more identical bytes as a repeat run, everything else as literal runs, every run
at most 128 bytes, never `80h`. A line whose encoding would be longer than the line is sent as
literal runs: 91 bytes for 90, 164 bytes (two runs) for 162. In a compressed job an all-zero
line is sent as `Z`. The compressed bytes are Prent's own and need not match an official
driver's; the decoded raster is tested to be identical. Not verified on hardware (BR-HW11).

### 4.2 When printing starts

- Over USB with **uncompressed** data, the newer references say the printer starts printing as
  data arrives, before the print command ("concurrent printing") [M] (QL800 §1 p.8).
- V6 says the same for USB, and adds that with TIFF compression on QL-580N/650TD/1050/1060N the
  printer waits for the print command [M] (V6 §2 p.4).

### 4.3 Compression support per model (Q-07)

| Model | TIFF compression [M] | Source |
|---|---|---|
| QL-500, QL-550, QL-560, QL-700 | **Not supported** | V6 p.5 (job data list), p.22–23 |
| QL-570 | **Conflicting** (BR-C13): the command heading includes QL-570, but the TIFF value and the job-data list exclude it | V6 p.5, p.22–23 |
| QL-580N, QL-1060N | Supported. V6 adds that the serial and LAN interfaces "should set" TIFF, which can be read as recommended or required on those interfaces (BR-C13) | V6 p.5, p.23 |
| QL-650TD | Supported **only on the serial interface** | V6 p.5, p.23 |
| QL-1050 | Supported | V6 p.5, p.23 |
| QL-600 | **Not supported** (compression command marked "QL-710W / QL-720NW Only") | QL600 p.10, p.16 |
| QL-710W, QL-720NW | Supported | QL600 p.10, p.36 |
| QL-800 | **Not supported** (and no `Z`) | QL800 p.35, p.37 |
| QL-810W, QL-820NWB | Supported | QL800 p.37 |
| QL-1100, QL-1110NWB, QL-1115NWB | Supported | QL1100 p.38 |
| QL-1100NWB | Unknown | — |

Consequence for TC-PJ-04 [D]: Tusj always requests compression. Two Tusj-relevant models differ:
**QL-700 has no compression**, while QL-820NWB has it.

**Decision D4-CMP:** compression is *disabled*, *preferred* or *required*.

- *Preferred* (the Tusj-compatible setting) uses TIFF where §4.3 documents support. Otherwise
  it falls back to uncompressed encoding, including where support is conflicting (QL-570,
  BR-C13) or unknown (QL-1100NWB).
- *Required* is rejected before submission on those models.
- *Disabled* never compresses.

Tusj's QL-700 printing therefore keeps working uncompressed.

## 5. Two-colour printing (Q-04)

Documented **only in QL800** (QL-800/810W/820NWB). The other three references define no
two-colour command, flag or status value [M]. The QL800 reference does not restrict two-colour
printing to particular models in the series [M]. The supplementary FAQ `BRO-WEB-FAQ-2COLOUR`
confirms two-colour printing on all three models. It also says high-resolution mode cannot be
combined with two-colour printing, and that the driver's two-colour mode must be on when the
black/red roll (DK-22251) is loaded (models-and-media §3.1) [M, web].

QL800 facts [M]:

- `w` (`77`) sends one colour plane of one raster line: `77 c n d1…dn`. `c = 01` is the "first
  colour" (high energy) and `c = 02` is the "second colour" (low energy). `n` is the byte count
  (p.34).
- For each raster line, the plane-1 command and the plane-2 command together count as one
  raster line (§2). The reference shows the uncompressed pair as 186 bytes: two commands of
  3 header bytes plus 90 data bytes each (p.36). The 186-byte total implies the length byte is
  decimal 90 (`5Ah`), although the reference prints it as "90" inside a hex byte sequence [D].
- Expanded mode (`ESC i K`) has a "two-colour printing" bit, numbered "1bit" in the reference,
  which is mask `01h` by the numbering rule in §1.2 [D] (p.39).
- The print-quality flag (`0x40` in `ESC i z`) is not valid for two-colour printing (p.36).

Not documented [U]:

- Which colour (black or red) is the high-energy plane and which is the low-energy plane.
- The media: no two-colour media appears in QL800's page-size, pin or status tables. So the
  geometry of `62red` is undocumented, and so is how the printer reports two-colour media in
  status (BR-Q04).
- How to print **black-only** content on two-colour media: two-colour mode with an empty second
  plane, or ordinary `g` lines in single-colour mode. Also what happens on a mismatch in either
  direction (TC-IM-07).
- Whether compression may be combined with `w`. The compression section mentions only the `g`
  command, and QL-800 has no compression at all.

Answer to Q-04: only the QL-800 series has a documented two-colour protocol. No model has
documented two-colour **media**. Black-only printing on `62red` needs hardware verification on a
QL-8xx before it can be offered (BR-HW04). On every other model, `62red` has no documented
basis (TC-IM-07: reject clearly).

## 6. Cutting (Q-06)

| Function | Command [M] | Meaning [M] |
|---|---|---|
| Auto cut | `ESC i M`, bit 6 (`40h`) | 1 = cut automatically, 0 = no auto cut |
| Cut every *n* labels | `ESC i A n`, *n* = 1–255, default 1 | With auto cut on, cut after every *n* labels |
| Cut at end | `ESC i K`, bit 3 (`08h`), default **on** | For multi-page jobs, whether to cut after the last page |

Model restrictions in V6 [M] (p.5, p.20–21), with conflicts between the job-data list and the
command headings (BR-C14):

| Model | Auto cut | Cut every *n* | Cut at end |
|---|---|---|---|
| QL-500 | **no** | no | no |
| QL-550 | yes | no | no |
| QL-560 | yes | heading yes, job-data list no | heading yes, job-data list no |
| QL-570, QL-580N, QL-700, QL-1050, QL-1060N | yes | yes | yes |
| QL-650TD | yes | no | yes (not on early firmware) |

The newer references put no model restriction on these commands [M].

Mapping Tusj behaviour to commands [D]:

- "Cut after each copy or label" (TC-PJ-02) is auto cut on, every 1 label.
- "No cut" (TC-PJ-07) is auto cut off.
- "Cut only at the end" (TC-PJ-07) is auto cut off with cut-at-end on, **or** auto cut on with
  *n* = the page count. The references do not say whether cut-at-end acts when auto cut is off
  [U] (BR-Q10).

Physical cutter presence is not stated as a hardware capability anywhere. It is implied only by
which models accept the auto-cut command [D]. TC-PJ-03 ("reject cut where there is no cutter")
can be implemented from the documentation for **QL-500 only**. For the others, documented
command support stands in for cutter presence until hardware confirms it (BR-HW05). Half-cut,
cut position and cut-after-feed amounts are not defined in any of the four references.

## 7. High-resolution mode

`ESC i K` bit 6 (`40h`): 600 dpi along the feed, 300 dpi across [M]. V6 limits it to
QL-570/580N/700. The newer references do not restrict it, except that QL1100's resolution
section lists 300 × 300 only (BR-C06). The references do not document lengths, margins or raster
counts in this mode (BR-Q06). Tusj does not use it.

## 8. Multi-page jobs and copies

[M] unless marked:

- Each page carries its own control codes, including a print information command with
  n9 = 0 on the first page and 1 on later pages, and its own raster count.
- Pages end with `0C`. The last page ends with `1A`.
- No reference defines a native copy count. Copies are printed as repeated pages [D, from the
  absence in all four references]. This fits TC-PJ-01: *N* copies are *N* pages in one
  submission.
- `ESC i A` with auto cut decides how many pages pass between cuts (§6).
- The references show the host waiting for a page's completion status before sending the next
  page over USB and serial (QL800 §1 p.8, flow charts §5.1, p.40). The network flow shows no
  waiting (status-and-transports.md §4). Whether a whole multi-page job may be written to USB in
  one burst, without reading status between pages, is not stated [U] (BR-Q11). It matters for
  TC-PJ-01 and TC-ST-04.

## 9. Reference per-page sequence (Q-15)

The order in which the references list the control codes, per family [M] (V6 p.5; QL600 p.10;
QL800 p.9–10; QL1100 p.9–10). No reference says the order is mandatory [U]:

1. `ESC i a 01`: V6 only for QL-580N/650TD/1050/1060N, all models in the newer references.
2. `ESC i ! n`: QL800 and QL1100 only (their examples use `00`, notification on).
3. `ESC i z` print information.
4. `ESC i M` various mode (auto cut).
5. `ESC i A n`: where supported, when auto cut is on.
6. `ESC i K` expanded mode (cut at end, high resolution, two-colour).
7. `ESC i d` margin: 35–1500 dots for continuous tape, 0 for die-cut.
8. `M 02` where compression is supported and chosen.
9. Raster lines (`g`, `Z`, or `w` pairs).
10. `0C` or `1A`. On QL-600, also `ESC i a FF` after the final `1A`.

The whole job is preceded once by the invalidate run and `ESC @` (§1.1). The references advise
requesting status once before sending print data, and sending nothing, not even a status
request, while the printer is printing [M] (QL800 §1 p.8, `ESC i S` p.26; V6 §2 p.4). Commands
outside the job (`ESC i a`, `ESC i !`) last until power-off [M]. A driver must therefore set
them explicitly in every job, because it cannot know what another host set before [D].

`M` has no documented default: QL800 p.33 lists 0 (none), 1 (reserved) and 2 (TIFF) without
marking one, and does not say how long the setting lasts. `ESC @` is described only as
"Initializes mode settings" (QL800 p.28). Whether initialisation selects no compression is
therefore not documented [U]. Prent sends `M 00` in every job where the reference defines `M`
(P25-CMP), and `M 02` in its place when the job is compressed (P33-CMP, issue #33).
