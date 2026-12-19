# DYMO Rhino cutter evidence

**Automatic cutting is unsupported on the original Rhino 6000.** Use the
keypad cutter. The standalone ESC E write succeeded, with no unsolicited
response in two seconds and USB status remaining at 0x18. No cut occurred.
A second test appended one ESC E after the complete verified 6000 print
job, including both final feed runs. That also produced no cut.

The shared OEM renderer contains two cut paths, between pages and at
document end. The 6000 configuration disables both and exposes no cut
selection. The 6500 enables them. The monitor recognizes ESC P in its
framing scanner but no cutter-related sender was identified. The evidence
does not justify sending further speculative commands.

## Evidence

- The [Rhino 6000 user guide](https://download.dymo.com/dymo/user-guides/Rhino/R6000/UG/R6000_UserGuide_en.pdf#page=20)
  describes keypad cutting, pausing between labels and feeding separately.
  Rhino Connect exposes no automatic cut option for this model.
- [DYMO's LabelWriter 450 reference, Appendix B, p. 25](https://download.dymo.com/dymo/technical-data-sheets/LW%20450%20Series%20Technical%20Reference.pdf#page=25)
  documents parameterless ESC E at label end on the **Duo tape mechanism**.
  Its eight-byte status format does not match the original Rhino. Neither
  the Duo's cutter bits nor its end-of-label requirement transfer by assumption.
- The private protocol draft records a two-byte instruction in the shared
  driver family. The [#61 handoff](https://github.com/eiaro/prent/issues/61)
  leaves the cut association tentative. Decoding the Rhino bulk streams in
  private OEM captures 14–19 by ESC D lengths found ESC A/B/C/D and SYN,
  zero ESC E commands and only single-byte 40 replies to ESC A.
  Captures 14 and 15 duplicate one another. The 9 mm GDI jobs end with
  130 blank steps. They establish neither a cut sequence nor a minimum feed.
- [Independent Rhino tests T1–T6](https://github.com/StevenWolfe/rhino-print/blob/main/docs/PROTOCOL.md)
  reported no cut on 19 mm tape, including after 64 blank steps in T6.
  The roughly 54-step head-to-blade estimate from another unit concerns
  clearing printed content. No electronic feed interlock, required print
  context, power condition, argument, acknowledgement or completion time
  has been established for ESC E on this model.

## Offline Rhino 6500 OEM comparison

The Windows OEM driver rendered the same capture 19 image on every page
via GDI to a dedicated FILE: queue. Both cutter settings were verified
by a PrintTicket to DEVMODE round trip. All other settings were identical
(9 mm form and width, landscape, centered, continuous paper off, black on
white, 180 dpi, 480 x 50 pixels). Files and settings stay private.

| Setting | Pages | Spool bytes | Feed steps | ESC E offsets, zero-based |
| --- | ---: | ---: | ---: | --- |
| CutAtPageEnd | 1 | 5,448 | 630 | 5,446 |
| CutAtPageEnd | 2 | 10,892 | 1,260 | 5,446 and 10,890 |
| ChainMarksAtPageEnd | 1 | 5,446 | 630 | none |
| ChainMarksAtPageEnd | 2 | 10,908 | 1,261 | none |

All four streams were reconstructed byte for byte. All begin with spool
width code `02` and one `ESC C 00`. Each image is the same 5,283-byte
raster, with 2,799 black pixels on head dots 45-94. The 6000 uses 44-93
for this source. The one-dot difference is consistent with different OEM
model offsets.

Each blank run below starts with its own `ESC D 00` followed by one SYN
per step. No minimum-length padding occurred. These full pages exceed
the 6500 renderer's 105-step minimum and do not exercise shorter jobs.

- Cut mode repeats 20 blanks, image, 75 blanks, 55 blanks and exactly
  `1B 45` per page. The first cut in the two-page case immediately
  precedes the next leader. No second profile command occurs.
- Single-page chain mode omits only the final two bytes. Two-page chain
  mode replaces the intermediate 55 blanks, cut and 20 blanks with a
  23-byte separator (one column at dots 39-41 and 84-86) and 75 blanks.
  It retains the final 75 and 55 blanks with no cut.

No extra enable, parameter, terminator or ESC P appears. These are
**spool files**. The language monitor strips the width byte, adds a
16-zero preamble and injects ESC A polls with reads at eligible write
boundaries. File captures cannot establish exact USB segmentation, poll
timing, class requests, responses or firmware requirements.
