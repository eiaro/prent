# Brother QL documentation findings: conflicts, open questions, verification, coverage

> **Archived historical record.** This snapshot preserves the development record.
> See the [documentation index](../../README.md) for current behavior.

Approved by the project maintainer on 2026-12-05, with the decisions in §0. The tags and
citation form are defined in [README.md](protocol-research-index.md#evidence-classes). IDs are stable: do not
renumber; add new entries at the end of each list.

- **BR-C**: conflict or defect inside one reference, or between references.
- **BR-Q**: open question or decision needed.
- **BR-HW**: specification that needs physical verification.

## 0. Maintainer decisions (2026-12-05)

| Ref | Decision | Resolves / affects |
|---|---|---|
| D4-PV | Independent implementation of functional interfaces from public manufacturer documentation is approved. This covers functional specifications, command values, status codes, dimensions and parameters, independently structured tables and independently generated fixtures. Manuals, figures, screenshots, extensive explanatory text and proprietary code are not reproduced. The contractual uncertainty is kept on record and accepted as project risk. No Brother licence or legal clearance is claimed. | PV-01 to PV-04 ([provenance decision 5](../../provenance.md#5-manufacturer-protocol-documentation-for-functional-interfaces)) |
| D4-CMP | Compression has three settings: **disabled**, **preferred** and **required**. Tusj compatibility uses *preferred*. Where compression is unsupported (or its support is conflicting, BR-C13), *preferred* falls back to uncompressed encoding and *required* is rejected before submission. | BR-Q09, TC-PJ-04, R-17 |
| D4-PRT | `printed` is reported only when sufficient printer evidence establishes completion. When confirmation is incomplete, the uncertainty is preserved (`sent` or `unknown`, never `printed`). The exact evidence rule is set from BR-HW06. The proposal in [status-and-transports §2](../../reference/brother-ql/status-and-transports.md#2-print-completion-evidence-q-10-tc-st-02-mg-05) is the starting hypothesis. | BR-Q12, TC-ST-02, MG-05 |
| D4-SENT | Write-only transports always report `sent`. | TC-ST-01, TC-ST-08, TC-ST-09 |
| D4-ORI | Raster orientation and bit order are established with **independently generated asymmetric hardware test patterns**, not by reading the figures. | BR-C03, BR-C12, BR-HW01 |
| D25-ORI | *Added 2026-12-06 (issue #25); amended the same day.* For **QL-820NWB** only: feed order as documented; under the viewing convention the first raster byte drives the right-hand end; logical column 0 at the last-byte end; MSB first [H] (BR-HW01 labels on 62 mm continuous tape). **`H-LLM` is the QL-820NWB production orientation.** On 62 mm it is print-verified [H]; the asymmetric margin mapping (Brother's "left" margin at the first data byte) is **mechanically derived [D]** from D25-MECH and is not print-verified. An `H-RLM` reading raised during the review was withdrawn and never recorded. Conflicting external reports are kept as [X] (hardware-verification.md, Results so far) and are not authoritative. Narrow-media printing (`BR-HW01-ALN-1`) is a future validation task, not a prerequisite. Nothing is concluded for QL-700 or other models. A partial resolution of BR-HW01. **Superseded by D27-ORI (2026-12-06, issue #27)** as the production orientation: `H-RLM` is the implementation rule and the derived margin letter `L` is withdrawn. The 62 mm print results stand and are consistent with `H-RLM` (identical bytes on symmetric layouts) | BR-HW01 (partly), BR-C03 (for QL-820NWB), BR-C12 (partly) |
| D25-MECH | *Added 2026-12-06 (issue #25).* Shared mechanical properties of QL printers with DK rolls, observed directly by the maintainer on a QL-820NWB: rolls are registered at a common reference edge, on the **left** seen from the front; labels exit **printed side down**. Recorded once for the family ([models-and-media.md §6.2.1](model-and-media-investigation.md#621-dk-roll-registration-and-label-exit-shared-mechanical-properties)), not re-investigated per model. Raster byte and bit order are still established per model *Amended by D27-ORI (2026-12-06):* the registration and exit observations stay on record; their consequence for the margin letter (`L`, models-and-media §6.2.1) is superseded by the black-box evidence (BR-C21) | BR-C03, BR-HW01 |
| D4-1100NWB | `QL-1100NWB` stays an unresolved compatibility identifier. No alias is invented. | BR-Q01, TC-ID-07 |
| D4-9100 | TCP port 9100 is a **configurable compatibility default**, unless manufacturer documentation establishes it. | BR-Q14, TC-CN-01, TC-CN-06 |
| D4-DEV | Status through the Linux device file is optional and does not block v0.1.0. | Q-09, BR-HW09, TC-ST-09 |
| D4-FEED | The 35-dot feed margin follows the documented model-specific semantics. On continuous tape it is a configurable margin of 35–1500 dots, with 35 the documented minimum. On die-cut media the command value is 0, and the label's length offset provides the blank. V6 model exceptions stay as documented and unresolved (BR-C07). *The BR-C07 clause is superseded by D35-FEED (2026-12-07): 0 on those models too, from driver output [B].* | Q-12, TC-MD-02, BR-HW10 |
| D4-CONF | Conflicting manufacturer specifications are never resolved silently by guessing. A conflicting item stays unsupported or unknown until documentation or hardware resolves it. | BR-C01 to BR-C20 |
| D4-SUP | Official Brother product specifications, consumables lists, support articles and user documentation may fill factual gaps, in a bounded way. | BR-Q04, BR-HW07 |

**Issue #7 decision (2026-12-05).**

| Ref | Decision | Resolves / affects |
|---|---|---|
| D7-Q05 | Model/media compatibility: **supported** combinations are accepted, **unsupported** combinations are rejected, and **unknown** combinations are rejected by default. The architecture may later accept an explicit override for unknown combinations, but such an override must never bypass known physical constraints or missing critical protocol parameters. No override is implemented in v0.1.0. Implemented in the core as `require_media_compatible` ([api.md](../sdk-development-reference.md#modelmedia-compatibility-br-q05-decision)). | BR-Q05, TC-MD-06, TC-ID-08 |

**Issue #19 decisions (2026-12-05).** Normative requirements for the initial model and media
registry, implemented in `prent.drivers.brother_ql_raster`
([api.md](../sdk-development-reference.md#brother-ql-raster-catalogue)).

| Ref | Decision | Resolves / affects |
|---|---|---|
| D19-SCOPE | Driver identifier `brother_ql_raster`. Model profiles for **QL-700** and **QL-820NWB** only. Monochrome media `12`, `29`, `38`, `50`, `54`, `62` and `62x29` only. Only the standard 300 × 300 dpi mode | TC-ID-02, TC-ID-04 (subset), BR-Q06 (stays deferred) |
| D19-IDS | The complete identifier inventory (19 models, 28 media) is kept, and documented identifiers are distinguished from implemented ones. Known but unimplemented identifiers are never reported as unknown. Specification data alone never makes a model or combination operationally supported | TC-ID-05, TC-ID-07, TC-ID-08 |
| D19-102 | `QL-700` + `102` is **unsupported** (excluded by V6). `QL-820NWB` + `102` stays **unknown** under D7-Q05 | R-19, TC-MD-06 |
| D19-Q02 | The name correspondence of the seven initial media identifiers is approved. No alias is invented for `QL-1100NWB`, `18` or `39x90`. `62red` and two-colour output are deferred | BR-Q02 (partly), BR-Q04 (deferred), D4-1100NWB |
| D19-GEO | Physical media properties stay separate from model-specific printable geometry; head width is not assumed to be printable width; Brother protocol parameters stay in the Brother package. BR-C07 stays unresolved where it affects the effective feed or encoding; the documented printable geometry may be implemented independently of it. Raster orientation is not guessed; BR-HW01 is kept | BR-C03, BR-C07, BR-HW01, BR-HW10, TC-MD-02 |
| D19-PV | The USB-IF Printer Class 1.1 and PyUSB provenance records from issue #17 are approved | [provenance.md](../../provenance.md#records) |

**Issue #21 decisions (2026-12-05).** Normative requirements for image preparation, implemented
in `prent.imaging` and `prent.drivers.brother_ql_raster.preparation`
([api.md](../sdk-development-reference.md#image-preparation), architecture decisions 48 and 49). The maintainer
also approved architecture decisions 45 to 47 and the provenance record of the issue #19
catalogue.

| Ref | Decision | Resolves / affects |
|---|---|---|
| D21-PIL | Pillow `>=10.4.0` is an optional dependency, `prent[image]`. Pillow stays outside `prent.core`; importing Prent works without it. Reusable monochrome operations are kept separate from Brother geometry validation. Driver contract version 1 is preserved | TC-PK-01, TC-PK-03 |
| D21-MONO | Accept `PIL.Image.Image`; never modify the caller's image; composite transparency against opaque white; Pillow's documented `"L"` conversion; the existing `Threshold` semantics exactly; output mode `"1"`; no dithering; no automatic resize, rotation or crop; common modes (`1`, `L`, `LA`, `RGB`, `RGBA`, palette with transparency) handled explicitly and unsupported inputs rejected. Default τ stays exactly 1/2; Tusj uses `Threshold.from_luminance(180)` | TC-IM-01, TC-IM-02, TC-IM-04, TC-IM-11, TC-IM-12, D-Q05, D-Q17, D-T180 |
| D21-GEO | The input width must equal the documented printable width. Continuous labels above the model's maximum length are rejected; those below the minimum are padded with white and **centred**, as Tusj does: `top = missing // 2`, `bottom = missing - top` (odd extra row at the bottom); images already at the minimum are unchanged. *Amended 2026-12-05: the first version required bottom padding, which the maintainer withdrew as a specification error.* Die-cut images must match the documented printable width and length. Effective raster dimensions are preserved. No full-head alignment, and the left/right pin margins are not turned into byte order: orientation stays unresolved (BR-HW01). BR-C07 does not prevent preparation; it remains a blocker for the affected encoding or execution | TC-IM-03, TC-IM-05, TC-IM-13 (not yet), BR-C03, BR-C07, BR-Q07 |
| D21-INT | The prepared monochrome image is the authoritative logical raster content for preview and encoding, with independent content: changing the original afterwards does not change it. `PreparedJob` is not built with placeholder payloads; no incomplete Brother driver is registered | TC-IM-06, TC-IM-08, TC-IM-10 |

**Issue #23 provisional choices (2026-12-05, awaiting maintainer review).** The uncompressed
raster encoder and the BR-HW01 diagnostics
([api.md](../sdk-development-reference.md#brother-ql-raster-encoding), architecture decision 50) need the values
below. They are **not** maintainer decisions and resolve no finding: each is either exposed as
an explicit setting or derived and labelled here, so that hardware results or a review can
change it.

| Ref | Choice | Evidence | Status |
|---|---|---|---|
| P23-ORI | No orientation is chosen. Eight named hypotheses (`H-LFM` … `H-RLL`): documented margin at the first data byte, end of the print area holding logical column 0, bit order. Every encoding call needs one explicitly | D4-ORI; BR-C03, BR-C12 | The orientation is decided: `H-RLM` is the implementation rule (D27-ORI, OEM raster output as reference, 311 [B] observations); the 62 mm QL-820NWB prints [H] are consistent with it. The encoder still takes the orientation explicitly; the driver applies the rule |
| P23-REC | `printer recovery` (`80h` in `ESC i z` n1) is a required setting with no default. The diagnostic procedure uses **on** for the first prints | V6 p.5 describes the flag as always on; V6's own example omits it (BR-C11); the newer references define the flag without that wording (raster-protocol.md §2) | Provisional; BR-C11 open (BR-HW03) |
| P23-FLG | On continuous media the print information marks media type (`02h`) and width (`04h`) as valid, not length (`08h`), with n4 = 0 | Continuous tape has no length; status reports length 0 for it (status-and-transports.md §1.3) [D]. The references' continuous examples are not summarised with their n1 | Derived [D]; unverified |
| P23-INV | QL-700 jobs start with 200 invalidate bytes, QL-820NWB jobs with 400 | QL800 §2.1 p.9 (part of initialisation). V6 §3.1 lists only `ESC @`; its USB flow charts send 200 to clear a job left in an error state (raster-protocol.md §1.1) | QL-820NWB documented; QL-700 documented as optional and sent because the printer ignores the bytes |
| P23-NOT | QL-820NWB jobs send `ESC i ! 00` (automatic status notification on) | The default and the BR-Q17 proposal (§7.4); the setting outlives the job (raster-protocol.md §9) | BR-Q17 still a maintainer decision |
| P23-MAR | The continuous margin defaults to 35 dots, the documented minimum; 35–1500 accepted | D4-FEED | BR-Q07, BR-HW10 open |
| P23-CUT | Cutter commands are explicit `CutterSettings` (`ESC i M`, `ESC i A` only with auto cut, `ESC i K`); `ESC i K` is always sent, so cut-at-end is never left to the printer's default | raster-protocol.md §6, §9 | BR-Q10, BR-HW05 open |
| P23-CMP | No `M` command is sent: compression is not implemented, and QL-700 has none | raster-protocol.md §4.3, §9 | **Superseded by P25-CMP** (issue #25), before any physical print |
| P25-CMP | Compression is still never selected, but a model whose reference defines `M` (QL-820NWB) is sent `M 00` after `ESC i d` in every job. QL-700 (no `M`) is unchanged | QL800 p.33: `M` lists 0 none, 1 reserved, 2 TIFF and marks no default, while `ESC i a` and `ESC i !` mark theirs. QL800 p.28: `ESC @` "Initializes mode settings" without saying which. QL800 p.5–6: `M` is page control code 8. Its duration is not stated, unlike `ESC i a`/`ESC i !` ("until the printer is turned off"). So uncompressed mode after `ESC @` is not established [U], and a TIFF mode set by another host (Tusj always requests compression) could make the printer read 90-byte lines as PackBits [D] | Approved by the maintainer, 2026-12-06 (#25). Both QL-820NWB labels printed as uncompressed lines with `M 00`; BR-HW11 open |
| P33-CMP | *Issue #33.* Where the job asks for compression and the model's capability is `SUPPORTED` (the seven models of raster-protocol.md §4.3 with TIFF on every interface), `M 02` replaces `M 00`, each full-head line is PackBits-encoded on its own (repeat runs of 3–128 bytes, literal runs of 1–128, never `80h`, literal fallback when longer than the line), and an all-zero line is sent as `Z`. `RasterJobSettings.compression` defaults to `DISABLED`, so existing jobs are unchanged; `PREFERRED` falls back and `REQUIRED` is rejected elsewhere (D4-CMP) | raster-protocol.md §1.2 (`Z` defined for every model except QL-800, valid in TIFF mode), §4.1, §4.3; BR-Q08; BR-C27 | Architecture decision 53, subject to review of the issue #33 pull request. BR-HW11 open |
| P23-DIE | Die-cut jobs are not encoded: QL-700 because of BR-C07; QL-820NWB because #23 covers continuous media only | BR-C07, D19-GEO | **Superseded by P35-DIE and D35-FEED** (issue #35) |
| P35-DIE | *Issue #35.* Die-cut and round labels are encoded as one fixed-length page: `ESC i z` type `0Bh`, width and length in mm, flags type + width + length (`0Eh`, `+80h` with recovery), exactly the printable length in lines (D29-OEM included, never padded), `ESC i d` 0 and no other margin accepted. Round labels use type `0Bh` with the diameter as width and length. On all 12 catalogued models since D35-FEED | raster-protocol.md §2 (V6's 29 × 90 mm example, n1 = `0E`; QL1100's 103 × 164 mm example), §9; models-and-media.md §6.3, §6.4 (D4-FEED, D35-FEED); status-and-transports.md §1.3 (round labels report the diameter for both) | Architecture decision 54, subject to review of the issue #35 pull request. Physical prints are integration tests (BR-HW10) |
| ~~P35-LEN~~ | *Withdrawn before merge.* The `ESC i z` length was to follow the status tables (153 for `102x152` on V6-1296, 87 for `60x86` on R100-1296) | Analogy with the 103 mm width | **Superseded by D35-LEN** |
| P37-PAGE | *Issue #37.* A job of *L* labels with *c* copies is *L* × *c* pages. The invalidate run and `ESC @` are sent once; every page repeats every control code a single-page job of the model sends (`ESC i a`, `ESC i !`, `ESC i z`, `ESC i M`, `ESC i A`, `ESC i K`, `ESC i d`, `M`), with `ESC i z` n9 = 0 on the first page and 1 on later pages and the page's own line count; `0C` ends every page but the last, `1A` the last. Copies are repeated pages (D27-COPY), in label-major order: each label's copies consecutive (`AABBCC`), the order of all 54 exported driver sequences; each label is packed and compressed once. `ESC i A n` is repeated on every page, so the interval counts pages of the expanded job, copies included. All labels of a job share one model and media. One label with one copy is byte-identical to the single-page job | raster-protocol.md §1 (parts 2–4 repeat per page), §2 (n9), §6, §8, §9; D27-COPY; blackbox-reference.md §8.2 (54 sequences [B]) | Architecture decision 55, subject to review of the issue #37 pull request. The references do not say whether a repeated `ESC i A` restarts the printer's label count [U]: physical cut behaviour across pages is BR-HW05. One-burst USB writing is BR-Q11 / BR-HW06 |
| P39-QUAL | *Issue #39.* `RasterJobSettings.priority` (`PrintPriority`, `SPEED` by default) selects speed or quality priority. Speed leaves bit 6 of `ESC i z` n1 clear, so default output is byte-identical to before; `QUALITY` sets `40h` on every page and keeps every other flag (`86h` → `C6h` on continuous tape with printer recovery; `0Eh` → `4Eh`, `8Eh` → `CEh` on die-cut and round media). No other command, raster line, line count, dimension, orientation or resolution changes: quality priority is not the 600 dpi bit of `ESC i K`. `QUALITY` is rejected (`UnsupportedCapabilityError`) where the model's `quality_priority` capability is not `SUPPORTED`; all 12 catalogued models support it | raster-protocol.md §2 (n1 `40h` in V6 p.20, QL800 p.36, QL1100 p.37; not valid for two-colour, QL800 p.36); blackbox-reference.md §18: 36 `quality` observations, raster unchanged on all 12 driver sets [B]; the maintainer's report of the laboratory's flags, `86h` speed and `C6h` quality on the tested continuous media at 300 × 300 dpi [B], not in the fixture | Architecture decision 56, subject to review of the issue #39 pull request. The physical effect of the flag is not documented [U] and not hardware-verified |
| P43-REQ | *Issue #43.* Over USB, `ESC i S` alone is sent before every job (not the invalidate run or `ESC @`, which would cancel printing), and packets are read until its reply (status type `00h`) within the `read` timeout. Everything before the reply is discarded as earlier activity; only packets after it are attributed to the job. No reply: the job is sent without status and reported `sent` | raster-protocol.md §1.2 (`ESC i S` for all models), §9 (one status request before print data is advised); status-and-transports.md §1 (reply to `ESC i S`; unsolicited packets) | Architecture decision 58, subject to review of the issue #43 pull request. Not verified on hardware: whether every model answers `ESC i S` in its power-on command mode (ESC/P on the QL-800 and QL-1100 series, raster-protocol.md §1.3), and whether a reply can be left over from another host [U] (BR-HW03) |
| P43-BUSY | *Issue #43.* A reply showing the printing phase (`01h`) before the job raises `printer_busy` and nothing is sent, because the job's status could not be told from the other job's | status-and-transports.md §1.5; raster-protocol.md §9 (send nothing while printing) | Provisional |
| P43-ERR | *Issue #43.* After the job, the first packet with any set error bit, or with status type `02h` (error) or `04h` (turned off), ends the job as `failed`; an error bit outside an error packet is not ignored. Each set bit is reported with its reference's meaning, or as `unknown_error_<byte>_bit_<bit>` (including bits marked "not used" and V6 error 2 bit 0, BR-C15) | status-and-transports.md §1.2, §1.4, §2 consequence 5; BR-Q15 | Provisional; BR-HW03, BR-HW06 |
| P43-DONE | *Issue #43.* Completion evidence: one "printing completed" (`01h`) per page of the transmitted payload, then a phase change to receiving (`06h`, phase `00h`). The page count is read from the payload by command lengths. Evidence gives `printed` only for a model verified by BR-HW06 (none), otherwise `sent` | status-and-transports.md §2 (the D4-PRT starting hypothesis); raster-protocol.md §1, §8 | **D4-PRT principle; exact rule still BR-HW06.** Whether an error can follow the last completion (§2 consequence 2) is open |
| P43-NOSYNC | *Issue #43.* A status stream that does not start with `80 20 42` is rejected (the job is `unknown`), never searched for the next header: skipped bytes could hold an error report | status-and-transports.md §1 (bytes 0–2) | Provisional |
| P43-MEDIA | *Issue #43.* Media type is decoded per family only (`0Ah`/`0Bh` on V6 and QL1100, `4Ah`/`4Bh` on QL800); any other value is reported as an unrecognised form, with its sizes, not guessed. Reported sizes are not compared with the configured media | BR-C16, D4-CONF; status-and-transports.md §1.3 (TC-MD-06 comparison is optional) | Provisional; BR-HW03 |
| P47-POLL | *Issue #47.* Over USB, a job of more than one 16 KiB part is written in consecutive parts, and status is read between them (each read waits at most 10 ms; at most 8 reads between two parts). Packets read then belong to the job, in order, after those that followed the reply; the evidence rule (P43-DONE) is unchanged | status-and-transports.md §2 (a page reports completion while the next is sent, concurrent printing), §3.4 (QL-700: USB sequential printing only); BR-HW05-INTERVAL observation (one of three completions received) | Provisional, decision 59. Whether unread packets are dropped (H1), and whether reading between parts receives them all, is not established: retest in hardware-verification.md |
| P47-STOP | *Issue #47.* A printer error read between parts ends the transmission: the rest of the job is not sent, and the job is `failed` with `interrupted` submission. Never resent | status-and-transports.md §2 (the flow charts show received data discarded after a cutter jam or end of tape, and the host resending; consequence 4: resending is a host decision, never automatic). No documented meaning for data sent after an error | Provisional. Not established: that every error discards the received data, what the printer holds afterwards, and how it recovers; to be observed on hardware (cover opened during a long job) |

**Issue #35 maintainer decisions (2026-12-07).** Given on PR #36 with black-box evidence [B]
from the existing `PRENT-LAB-BB1` captures, inspected by the laboratory for control codes. That
evidence is reported by the maintainer; it is not in the reviewed fixture, which records raster
geometry only and is unchanged.

| Ref | Decision | Resolves / affects |
|---|---|---|
| D35-FEED | **Supersedes the BR-C07 clause of D4-FEED.** The official drivers of QL-550 (12 observations), QL-570 (12), QL-580N (12) and QL-700 (14) send `ESC i d` 0 on every fixed-length page captured: 50 consistent observations [B]. BR-C07 is resolved for implementation: the die-cut margin value is 0 on these four models, as on every other catalogued model, and die-cut and round labels are encoded on them. Physical testing (BR-HW10) is ordinary integration testing, not an implementation gate. The V6 text of BR-C07 stays on record | BR-C07; D4-FEED, P23-DIE, P35-DIE; BR-HW10 |
| D35-LEN | **`ESC i z` width and length follow the official drivers' print information [B]**: `102x152` is sent as 102 × 152 on QL-1050 and QL-1060N, and `60x86` as 60 × 86 on QL-1100 and QL-1110NWB, as their drivers send them; the status-table lengths 153 (V6, BR-C17) and 87 (QL1100, BR-C18) are not used in print information. Status-table values are not assumed to apply to print information. Replaces the provisional P35-LEN | BR-C17, BR-C18 (for print information only; the status media-match check stays open); P35-LEN |
| D35-W104 | *Maintainer, 2026-12-07, PR #36.* **The 103 mm print-information width 104 is confirmed by driver output [B].** All eight existing captures (QL-1050, QL-1060N, QL-1100, QL-1110NWB; `103X1` and `103x164` each) send `103X1` as width 104, length 0 and `103x164` as width 104, length 164, the values Prent already sends (QL1100's `ESC i z` example [M], p.37). No runtime change. Media identifiers and model/media support are unchanged: `103` and `103x164` stay supported on QL-1100 and QL-1110NWB and unknown on QL-1050 and QL-1060N (BR-C26), because a driver's output does not identify media for a model (D27-NOINFER) | D35-LEN (103 mm check, which recorded [B] evidence as missing); `103`, `103x164` |

**Issue #27 design decisions (2026-12-06).** Given by the maintainer with the issue #27
assignment, for the Brother QL implementation work that follows. None is implemented by #27,
which only reviews the black-box reference dataset ([blackbox-reference.md](blackbox-reference.md)).

| Ref | Decision | Affects |
|---|---|---|
| D27-COPY | Copies are explicit raster repetition: each unique image is rasterized once and its raster data reused for later copies. Inconsistent Brother/CUPS copy expansion is not reproduced | TC-PJ-01, BR-Q11 |
| D27-NOFEED | Destructive legacy feed behaviour is not reproduced | TC-MD-02, BR-HW10 |
| D27-NOPAD | Unnecessary fixed-length legacy padding is not reproduced | TC-IM-05 |
| D27-NOPAGE | CUPS page-size restrictions are not inherited | TC-MD-06 |
| D27-NOREDUNDANT | Redundant commands are not sent merely for byte-for-byte equivalence with a driver | raster-protocol.md §9 |
| D27-BITPOS | Observed raster bit positions are kept distinct from physical print-head positions | BR-C03, BR-HW01 |
| D27-NOINFER | No hardware capability is inferred, either way, from options a CUPS driver lacks | BR-C13, AGENTS.md §9 |

**Issue #27 maintainer decisions on the review (2026-12-06).**

| Ref | Decision | Resolves / affects |
|---|---|---|
| D27-ORI | **`H-RLM` is the implementation rule** for Brother QL raster lines (Brother's "right" margin at the first data byte, column 0 at the last-byte end, MSB first), resolved, not provisional. The OEM driver's raster output is the reference: Prent produces raster data equivalent to it for equivalent inputs; the physical orientation and internal addressing of the print head are irrelevant to the decision. The 311 consistent asymmetric black-box observations [B] of all 12 driver sets are sufficient evidence. The mechanical deduction that supported margin letter `L` (D25-ORI, D25-MECH consequence) is superseded. The 62 mm prints on QL-820NWB [H] are consistent with the rule (`H-LLM` and `H-RLM` are byte-identical on symmetric layouts). Physical testing (`BR-HW01-ALN-1` on 29 mm, QL-700, #25) is ordinary integration testing, not an approval gate. Applies to the 12 models whose OEM output was observed. #27 changes no runtime code: the encoder keeps its explicit orientation parameter, and the driver applies the rule | BR-Q19, BR-C21; BR-HW01 (orientation), BR-C03 |
| D27-BB | The [B] evidence class, the dataset's provenance record and the disposition method of [blackbox-reference.md](blackbox-reference.md) are approved. [M] and [D] keep their meanings. A page is not excluded solely because it lacks a Prent identifier or is missing from the model's reference: it is deferred, or conflicting where documentation contradicts it. The dataset keeps `review_required: true`. The driver licence review (PV-05) stays open | BR-Q21 |
| D27-COORD | The laboratory decoder's bit numbering is verified with Pillow: bit 0 is the MSB of the first raster byte; horizontal mirroring reverses image columns, not the raster row order | BR-Q18 |
| D27-C02 | BR-C02 and BR-C04 stay unresolved: identical QL-1050 and QL-1100 driver output does not establish independent hardware geometry. *Superseded for raster geometry by D29-OEM (2026-12-06)*; that the output does not establish hardware geometry still holds | BR-Q20 |
| D29-Q02 | *Maintainer, 2026-12-06 (issue #29, PR #30).* The name correspondence of models-and-media.md §3 is approved for every documented media identifier: `102`, `103`, `17x54`, `17x87`, `23x23`, `29x42`, `29x90`, `39x48`, `52x29`, `54x29`, `60x86`, `62x100`, `102x51`, `102x152`, `103x164`, and `d12`/`d24`/`d58` = "12/24/58 mm Dia". No alias for `18` or `39x90`; `62red` stays deferred | BR-Q02 |
| D29-OEM | *Maintainer, 2026-12-06 (issue #29, PR #30).* For **raster geometry** (print-area pins, printable length), consistent model-specific OEM driver output [B] may take precedence over conflicting documentation; agreement of both is not required. **Media identification** (whether a model's reference lists a media) stays with the documentation: a page a driver offers does not identify a media (D27-NOINFER). Documented values and discrepancies are preserved on record. OEM geometry is not evidence of a physical hardware limit. Applied: BR-C02, BR-C04, BR-C22 to BR-C25 resolved from the captures; BR-C26 not (identification). Orientation (D27-ORI) is not reopened | BR-C02, BR-C04, BR-C22 to BR-C26, BR-Q20 |

## 1. Conflicts and defects in the references

None of these was "fixed" by choosing a value. Each one blocks only the parts it names.

| ID | Where | Conflict | Affects | Blocks |
|---|---|---|---|---|
| BR-C01 | QL600 `g` p.33 vs pin table p.24 and compression text p.37 | Uncompressed raster byte count is given as **104** in the command definition, but as **90** (720 pins) in the pin table and compression text. 104 × 8 = 832 does not match a 720-pin head [D] | QL-600, QL-710W, QL-720NW | Raster encoding for that family, until resolved by maintainer review or hardware (BR-HW01) |
| BR-C02 | QL1100 pin tables p.23–24 | Rows do not sum to the 1296-pin head: `62` continuous 544 + 696 + 44 = 1284; `62x29` and `62x100` 554 + 696 + 56 = 1306. The V6 rows for the same media on the QL-1050 (also 1296 pins) are 544 / 696 / 56 and do sum [D] | `62`, `62x29`, `62x100` on QL-1100/1110NWB/1115NWB | Alignment of these media on that family. V6 values must not be substituted without a decision. *[B], issue #27:* the QL-1100 and QL-1110NWB drivers use the V6-1296 layout (544 / 696 / 56), but in captures byte-identical to the QL-1050 driver's, so this is not independent evidence. Stays unresolved (D27-C02). **Resolved for raster geometry (D29-OEM, #29):** Prent uses 544 / 696 / 56 on QL-1100 and QL-1110NWB, from their driver output; the documented rows stay on record |
| BR-C03 | All newer references §2.3.5 figure vs the compression figure | From text-label positions, the first raster byte appears at the right-margin end in one figure and at the "0 pin" end in the other. Which physical end the first byte drives, and how "left/right margin" relates to byte order, is unresolved. *For QL-820NWB (2026-12-06):* first byte on the right in the reading position [H]; Brother's "left" margin at the first byte [D] (D25-MECH, D25-ORI), so the figure placing the first byte at the right-margin end does not match that model. Other models unresolved. *[B], issue #27:* every official driver set puts the "right" margin at raster bit 0, as the §2.3.5 figure places the first byte (BR-C21); `H-RLM` is the implementation rule (D27-ORI) | All models | TC-IM-13 alignment and any encoder fixture. Needs a maintainer's visual check of the figures and BR-HW01 |
| BR-C04 | V6 p.12 vs QL1100 p.24 | `23x23` on a 1296-pin head: 976 / 236 / 84 (V6) vs 975 / 236 / 85 (QL1100). Each sums correctly | One-pin placement difference between QL-1050/1060N and the QL-1100 family | Nothing, if each family uses its own reference. Recorded for awareness. *[B], issue #27:* the QL-1100-family drivers use 84 (the V6 value), in captures identical to the QL-1050 driver's. Stays unresolved (D27-C02). **Resolved for raster geometry (D29-OEM, #29):** 976 / 236 / 84 on QL-1100 and QL-1110NWB |
| BR-C05 | V6 p.9 vs QL1100 p.20 | `102x51` length offset 35 dots (3.0 mm, V6) vs 36 dots (3.05 mm, QL1100). With 36, offset + printable + offset = 598 ≠ the 596-dot label [D] | `102x51` on the QL-1100 family | Preview feed for that combination only |
| BR-C06 | QL1100 §2.3.1 p.17 vs `ESC i K` p.40 | The resolution table lists 300 × 300 only, while the expanded-mode command defines a 600 dpi bit | QL-1100 family | Nothing for v0.1.0 (Tusj uses 300 dpi) |
| BR-C07 | V6 p.10 vs p.22 | Die-cut margin exception: "35 dots for 12 mm Dia on QL-500/550/560/570/580N/700" vs "35 dots on QL-550/560/570/580N/700" with no label named | `d12` (and perhaps all die-cut) on V6 models | `ESC i d` value for die-cut media on V6 models. *Resolved for implementation by D35-FEED (#35): the drivers send 0 [B]* |
| BR-C08 | QL1100 `Z` p.35 | States that QL-800 does not support `Z`: text that only makes sense in the QL800 reference [D] | Editorial | Nothing |
| BR-C09 | QL600 p.16, QL800 p.16, QL1100 p.16 | The sample description shows various mode as `…4Dh+00H` but says auto cut is selected, while auto cut is `40h` everywhere else [D] | Editorial | Nothing |
| BR-C10 | QL600 p.10, QL800 p.9 | The print-information example is for 102 mm continuous tape, which neither family lists | Editorial | Nothing |
| BR-C11 | V6 p.5 vs p.20 | Flag `0x80` ("printer recovery") is described as always on, yet the V6 example omits it | `ESC i z` n1 on V6 models | Fixture choice. Needs a decision or BR-HW03 |
| BR-C12 | Compression explanation in all newer references | Says uncompressed line data is "offset + print-area pins", while `g` fixes uncompressed `n` at the full head width | All newer families | Clarified only by BR-HW01 |
| BR-C13 | V6 p.5, p.22–23 | Compression: the command heading lists QL-570, but the TIFF value and job-data list do not. QL-580N/1060N: serial and LAN "should set" TIFF (required or advised?) | QL-570, QL-580N, QL-1060N | Compression decision for those models (BR-Q09) |
| BR-C14 | V6 p.5 vs p.21 | `ESC i A` and `ESC i K`: the command headings include QL-560, the job-data list excludes it | QL-560 | Cut-every-*n* / cut-at-end on QL-560 |
| BR-C15 | V6 p.15 vs p.20 | Error-2 bit 0 is "not used", but `ESC i z` says that bit reports wrong media | V6 models | Wrong-media detection on V6 models (BR-HW03) |
| BR-C16 | V6, QL1100 vs QL600, QL800 | Status media type for continuous / die-cut is `0Ah` / `0Bh` vs `4Ah` / `4Bh` | Status decoding per family | Nothing, if decoded per family. Confirm with BR-HW03 |
| BR-C17 | V6 p.16 vs QL1100 p.29 | Status length for `102x152`: 153 vs 152 | Media check for `102x152` | Media-match check for that media |
| BR-C18 | QL600 p.29, QL1100 p.29 vs QL800 p.29 | Status length for `60x86`: 87 vs 86 | Media check for `60x86` | Media-match check for that media |
| BR-C19 | V6 §7 p.35–36 | Printer-class packet sizes: 16 bytes for the IN endpoint, while the OUT endpoint's size is ambiguous in the extracted text (16 or 64) | V6 models over USB | Nothing, if read from descriptors (BR-HW02) |
| BR-C20 | QL1100 p.21, p.20 | Values off by one against their own millimetre figures: minimum 25.4 mm = 301 dots (exactly 300), maximum 3000 mm = 35434 (V6: 35433), `103x164` label 1941 vs 1822 + 2 × 59 = 1940 [D] | QL-1100 family length validation | Nothing, if the documented dots are taken as authoritative (models-and-media §6.1) |
| BR-C21 | D25-ORI [D] vs black-box observations [B] (issue #27) | All 12 official driver sets put Brother's "right" margin at raster bit 0 on every documented asymmetric layout (311 observations, none with the "left" margin there; assumption A1). For QL-820NWB this contradicts the margin letter `L` that D25-ORI derives from D25-MECH; only `H-RLM` reproduces the drivers. The [H] components (`y` = `L`, `z` = `M`) agree with [B] (blackbox-reference.md §7) | Asymmetric media on QL-820NWB; the margin side on every model | Nothing. **Resolved 2026-12-06 by D27-ORI:** `H-RLM` is the implementation rule and the derived letter `L` is superseded; physical prints are integration tests |
| BR-C22 | QL800 pin table vs [B] | `54x29`: documented 59 / 602 / 59; the QL-800-family drivers print 596 dots with 70 at bit 0 and 54 at the far end | `54x29` on QL-800/810W/820NWB | Implementing `54x29`. **Resolved (D29-OEM, #29):** 54 / 596 / 70 (70 at the first byte under H-RLM); tape and label sizes as documented |
| BR-C23 | QL600, QL800, QL1100 vs [B] | `60x86` printable length: documented 954; the QL-800- and QL-1100-family drivers emit 944 lines, and so does the QL-700 driver, for which V6 does not list the media | `60x86` | Implementing `60x86`. **Resolved (D29-OEM, #29):** printable length 944 on the QL-800 and QL-1100 families; label length 1024 as documented. QL-700: V6 does not identify the media, so it stays unknown |
| BR-C24 | QL600, QL800, QL1100 vs [B] | `29x42` printable length: documented 425; the drivers emit 426 lines, the QL-700 driver included (not listed by V6) | `29x42` | Implementing `29x42`. **Resolved (D29-OEM, #29):** printable length 426 on the QL-800 and QL-1100 families; label length 495 as documented. QL-700: unknown, as `60x86` |
| BR-C25 | V6 and QL1100 pin tables vs [B] | `102` continuous on 1296-pin heads: documented 76 / 1164 / 56; the drivers print 1146 dots with 74 at bit 0 and 76 at the far end (18 dots narrower on the bit-0 side). The die-cut 102 mm labels match the tables | `102` on QL-1050/1060N/1100/1110NWB | Implementing `102` on those models. **Resolved (D29-OEM, #29):** 76 / 1146 / 74 on all four; tape width 1200 and width offset 18 as documented |
| BR-C26 | QL1100 pin table vs [B] from the V6-1296 drivers | V6 lists no 103 mm media, yet the QL-1050/1060N drivers offer `103X1` and `103x164` with the 102 mm layout (56 / 1164 / 76). QL1100, the other 1296-pin reference, documents 103 mm as 58 / 1200 / 38. `103x164` length 1822 agrees | `103`, `103x164` on QL-1050/1060N (undocumented, unknown under D7-Q05) | Nothing: the combination stays unknown. *D29-OEM (#29):* the raster geometry is observed, but V6 does not identify 103 mm media (nor their `ESC i z` and status width), so the combination stays unknown |
| BR-C27 | Compression explanation in all four references (raster-protocol.md §4.1) | A line that would grow is to be sent as one literal run of head width + 1 bytes. For a 162-byte line (1296-pin heads) that is a count byte of 161, which as a signed count byte is a repeat run (-95), and a literal run holds at most 128 bytes [D] | QL-1050, QL-1060N, QL-1100, QL-1110NWB with compression | Nothing. *Issue #33:* Prent sends such a line in literal runs of at most 128 bytes (164 bytes for a 162-byte line), which decode to the line under the documented run rules; 90-byte lines get the single 91-byte run. Hardware: BR-HW11 |

## 2. Open questions and decisions

| ID | Question | Kind | Serves |
|---|---|---|---|
| BR-Q01 | What is `QL-1100NWB`? A distinct model, a regional name, an alias, or a naming error? No reference, PID or status code exists for it (models-and-media §2.2) | **Decided (D4-1100NWB)**: stays unresolved, no alias | TC-ID-07, R-12 |
| BR-Q02 | Confirm the name correspondence between identifiers and reference media (models-and-media §3), in particular that `dNN` = "NN mm Dia" and that `39x90` is **not** assumed to be 38 × 90 mm | **Decided (D19-Q02, D29-Q02)**: approved for every documented media identifier; no alias for `18` or `39x90` | TC-ID-04, TC-ID-07, Q-14 |
| BR-Q03 | QL1100 marks some media as unsupported on QL-1115NWB. For continuous tape the mark is on the 103 mm row. In the die-cut tables the mark's row cannot be identified from extracted text; 103 × 164 mm is assumed and needs a visual check | Maintainer visual check | TC-ID-07, TC-MD-06 |
| BR-Q04 | `62red`: two-colour media geometry, status reporting, colour-plane mapping (which plane is red), and how to print black-only content on it. Partly answered by supplementary sources: DK-22251 is 62 mm continuous, black/red on white, and two-colour printing applies to QL-800/810W/820NWB (models-and-media §3.1). Printable geometry, status codes and plane mapping are still undocumented | Hardware (BR-HW04) | TC-IM-07, TC-ID-04, Q-04 |
| BR-Q05 | Adopt the disposition rule in models-and-media §5 (excluded → unsupported; not listed → unknown; undocumented identifier → known name with no specification)? | **Decided (D7-Q05)**: unsupported and unknown combinations are both rejected; no override in v0.1.0 | TC-ID-07, TC-ID-08, R-01, R-03 |
| BR-Q06 | Geometry and length limits in 600 dpi mode (not documented) | Deferred; not needed for Tusj | TC-MD-03 |
| BR-Q07 | Does the documented minimum length include the feed margins? This decides how much TC-IM-05 pads | Hardware (BR-HW10) | TC-IM-05, TC-MD-04 |
| BR-Q08 | PackBits count byte `80h` (−128) is not defined. Prent should never emit it. Confirm | Maintainer decision | TC-PJ-05 |
| BR-Q09 | Compression semantics: *prefer* (send uncompressed where unsupported, e.g. QL-700) or *require* (reject)? With *require*, Tusj's QL-700 setup fails | **Decided (D4-CMP)** | TC-PJ-04, R-11 |
| BR-Q10 | Does cut-at-end apply when auto cut is off? How should "cut only at end" be encoded? | Hardware (BR-HW05) | TC-PJ-07 |
| BR-Q11 | Over USB, may a multi-page job be written in one burst, or must the host wait for each page's status? This matters for one-submission copies and outcome attribution | Hardware (BR-HW06) and decision | TC-PJ-01, TC-ST-04, R-16 |
| BR-Q12 | What evidence gives `printed`? Proposal in status-and-transports §2: last page "printing completed" + phase change to waiting, with no error, USB only. And how does `failed` express possible partial output? | **Principle decided (D4-PRT)**; exact rule pending BR-HW06 | TC-ST-02, TC-ST-04, MG-05 |
| BR-Q13 | Can a QL-700 print in mass-storage (Editor Lite) mode, PID `0x2049`? | Hardware (BR-HW07) | TC-CN-13 |
| BR-Q14 | The raw TCP port (9100) and any status over TCP are undocumented in these references. Look for another Brother network reference, or verify on hardware | **Decided (D4-9100)**: configurable default; network status still BR-HW08 | TC-CN-06, TC-ST-10 |
| BR-Q15 | Status decoder strictness: validate only bytes 0–2 and the size, and report unknown or "not used" bits as unknown conditions instead of dropping them | Maintainer decision | TC-ST-03 |
| BR-Q16 | Optionally check the configured model against status bytes 3–4 before printing? | Maintainer decision (optional) | TC-MD-06 |
| BR-Q17 | Always leave automatic status notification on (`ESC i ! 00`) on the QL-800 and QL-1100 families? | Maintainer decision | TC-ST-02, TC-ST-06 |
| BR-Q18 | Confirm the black-box export's coordinates with the laboratory: bit positions in transmission order, MSB of the first data byte first (A1), and `mirror-horizontal` meaning the input's column 0 at the last active bit (A2); add both to the export schema | **Decided (D27-COORD)**: verified by the laboratory with Pillow | BR-C21, BR-HW01 |
| BR-Q19 | In view of BR-C21: suspend D25-ORI's derived margin letter, so that `H-LLM` stays approved only where print-verified (symmetric layouts on QL-820NWB)? Make `BR-HW01-ALN-1` on narrow tape a prerequisite for asymmetric QL-820NWB media, sending `H-RLM` first? | **Resolved (D27-ORI)**: `H-RLM` is the implementation rule; the OEM raster output is the reference; physical prints are integration tests, not a gate | BR-HW01, TC-IM-13 |
| BR-Q20 | May [B] resolve BR-C02 and BR-C04 in favour of the V6-1296 values? The QL-1100-family drivers emit the QL-1050 driver's bytes for those media, so [B] is not independent of V6 | **Decided (D27-C02)**: no; BR-C02 and BR-C04 stay unresolved. **Superseded (D29-OEM)**: resolved for raster geometry from the QL-1100-family driver output | BR-C02, BR-C04 |
| BR-Q21 | Approve the [B] evidence class, the dispositions of the 624 observations and the dataset's provenance record (PV-05) | **Decided (D27-BB)**: approved; PV-05 stays open | blackbox-reference.md §5 |

The provenance questions about the documents' usage conditions are tracked as PV-01 to PV-04 in
[provenance.md](../../provenance.md#open-questions).

## 3. Specifications requiring physical verification

No hardware test was performed for this issue. Tusj's hardware targets are QL-700 (USB) and
QL-820NWB (network) (TC-ID-02). Use synthetic patterns only. Record results in
[hardware-verification.md](hardware-investigations.md).

| ID | What to verify | Minimum hardware | Resolves |
|---|---|---|---|
| BR-HW01 | Raster bit and byte order, and which head end the first byte drives: print a test pattern with distinct marks in the first and last bytes and in the MSB and LSB of one byte, on 62 mm and a narrow tape. **Prepared (#23):** payloads `BR-HW01-ORI-1` (62 mm) and `BR-HW01-ALN-1` (narrow) and the procedure in [hardware-verification.md](hardware-investigations.md#br-hw01-raster-orientation-diagnostics). **Partly resolved (#25):** QL-820NWB `H-LLM` (D25-ORI): 62 mm continuous print-verified, margin side mechanically derived (D25-MECH). **Open:** QL-700; narrow-media print validation (`ALN-1`) kept as a future task. *Issue #27:* the orientation is decided by D27-ORI (`H-RLM`, OEM raster output as reference). The remaining prints, `ALN-1` on 29 mm and QL-700, are ordinary integration tests | QL-700, QL-820NWB; a 1296-pin model later | BR-C01, BR-C03, BR-C12, BR-C21 |
| BR-HW02 | USB descriptors: interface number, endpoint addresses, packet sizes, serial-number string length | QL-700, QL-820NWB | BR-C19, TC-CN-05 |
| BR-HW03 | Status packets: identification bytes, media type values (`0Ah` vs `4Ah`), media width and length, error bits for no media, cover open and wrong media | QL-700, QL-820NWB | BR-C11, BR-C15, BR-C16, TC-ST-03, TC-ST-06 |
| BR-HW04 | Black-only printing on two-colour 62 mm media, and what status reports for that media | QL-820NWB with two-colour media | BR-Q04, TC-IM-07 |
| BR-HW05 | Auto cut, cut every *n*, cut at end, and no-cut, on endless and die-cut media | QL-700, QL-820NWB | BR-Q10, TC-PJ-02, TC-PJ-03, TC-PJ-07 |
| BR-HW06 | Status sequence for single and multi-page jobs over USB, including a forced error (open the cover or run out of media) on the last page; whether an error can follow the last "printing completed" | QL-700 | BR-Q11, BR-Q12, TC-ST-02, TC-ST-04 |
| BR-HW07 | Editor Lite / mass-storage behaviour: QL-700 PID `0x2049`; QL-800-series equivalent, USB signature and status quirks | QL-700, QL-820NWB | BR-Q13, TC-CN-13, AGENTS.md §13 |
| BR-HW08 | Network: port 9100 acceptance, whether `ESC i S` returns anything over TCP, behaviour while the printer is busy | QL-820NWB | BR-Q14, TC-CN-06, TC-ST-10 |
| BR-HW09 | Linux `/dev/usb/lpN`: writing a job; whether a read returns status | QL-700 on Linux | Q-09, TC-ST-09 |
| BR-HW10 | Feed: 35-dot margin on continuous tape; physical blank on die-cut labels; minimum-length behaviour with padding | QL-700, QL-820NWB | BR-C07, BR-Q07, TC-MD-02, TC-IM-05 |
| BR-HW11 | TIFF compression on QL-820NWB; uncompressed on QL-700; that `Z` is not used on QL-800 | QL-700, QL-820NWB | TC-PJ-04 |

## 4. Tusj regression observations compared

Tusj's assertions (tusj-compatibility.md §5.4) [T] compared with the references [M] and with
Prent's arithmetic [D]. They are compared, not adopted as sources.

| Tusj assertion [T] | Documented value | Result |
|---|---|---|
| `62`: tape 62 mm | 62 mm continuous; 732 dots tape width (61.98 / 62.0 mm) [M] | Agrees |
| `62`: printable width 696 dots | 696 [M] (all families) | Agrees |
| `62`: feed 35 dots | Margin can be set from 35 to 1500 dots; 35 is the minimum and the references' example [M] | Agrees as a chosen value, but feed is a job parameter, not a media property (models-and-media §6.4) |
| `62`: endless | continuous [M] | Agrees |
| `62`: printable 58.9 mm | 58.9 mm (QL800); 696 × 25.4 / 300 = 58.93 [D] | Agrees |
| `62` with a 236-dot image: length 25.9 mm, feed 3.0 mm | (236 + 2 × 35) × 25.4 / 300 = 25.91 mm; 35 dots = 2.96 mm [D] | Agrees, given a 35-dot margin at both ends [M] |
| `62x29`: die-cut, printable height 271, feed 0 | die-cut [M]; printable 696 × 271 [M]; margin command value 0 [M]; physical length offset 35 dots per end [M] | Agrees. Note that "feed 0" is the command value: there are still 35 blank dots at each end of the label |
| `29`: printable width 306 | 306 [M] | Agrees |
| `62red`: two-colour | No two-colour media documented [U] | **Not confirmable**: a documentation gap, not a contradiction (BR-Q04) |
| `62`, `29`: `tape_mm` 62, 29 | nominal widths [M] | Agrees |
| Minimum endless length QL-820NWB 150 dots, QL-500 295 dots | 150 (QL800 p.21) and 295 (V6 p.10) [M] | Agrees |
| Layout reference width 696 dots ("62 mm tape at 300 dpi") | 696 at 300 dpi [M] | Agrees |

**No numeric conflict** with Tusj's regression observations was found. Consequences for
TC-MD-05 and TC-MD-07:

- The 62 mm media, which Tusj uses by default, have consistent documented geometry on the
  720-pin families (QL-700, QL-820NWB). Only the QL-1100 family is affected by BR-C02.
- Tusj's fixed 300 dpi (R-04) agrees with the documented base resolution of every model. 600 dpi
  is an optional mode that Tusj does not use.
- `QL-820NWB` + `102` and `QL-700` + `102` are not documented and excluded respectively
  (models-and-media §4). Tusj's `test_layout.py` renders `102` only as an endless *width*, with
  no model, so no existing assertion conflicts. A stored configuration with that pair would be
  rejected (R-03).

## 5. Tusj open questions (Q-02–Q-15)

| Q | Outcome | Where |
|---|---|---|
| Q-02 | **Largely answered** [M]: 300 dpi base for every documented model; head 720 or 1296 pins; per-media printable width and pin offsets per family; dimensions are per *model family and media*. Blocked by BR-C03 (orientation), BR-C02 (QL-1100 62 mm), BR-C01 (QL-600 family) | models-and-media §2, §6 |
| Q-03 | **Answered** [M]: minimum and maximum per model; die-cut lengths fixed. Open: BR-Q07, rounding BR-C20 | models-and-media §2, §6.5 |
| Q-04 | **Partly answered**: two-colour protocol only in the QL-800 series (all three models, per `BRO-WEB-FAQ-2COLOUR`). DK-22251 is 62 mm black/red continuous (`BRO-WEB-QL800-SUPPLIES`). Raster geometry and black-only printing on `62red` still unresolved (BR-Q04, BR-HW04) | raster-protocol §5, models-and-media §3.1 |
| Q-06 | **Partly answered** [M]: auto cut, cut every *n* and cut at end are documented, with per-model V6 restrictions; QL-500 has no auto cut. Cutter presence is otherwise only implied; BR-Q10, BR-C14 | raster-protocol §6 |
| Q-07 | **Answered** [M] per model, with conflicts BR-C13; semantics decided (D4-CMP) | raster-protocol §4.3 |
| Q-08 | **Answered (negative)** [M]: the documented network flow has no status; outcome stays `sent` (D4-SENT). Port 9100 is a configurable default (D4-9100) | status-and-transports §4 |
| Q-09 | **Not documented; optional** (D4-DEV): device-file outcome is `sent`; status reading is a future option (BR-HW09) | status-and-transports §5 |
| Q-10 | **Layout answered** [M]; principle for `printed` decided (D4-PRT); exact evidence rule from BR-HW06 | status-and-transports §1, §2 |
| Q-11 | **Partly answered** [M]: VID/PID for every documented model, endpoints, serial descriptor, QL-700 mass-storage PID; Editor Lite lamp and button on QL-700 and QL-1110NWB (`BRO-WEB-FAQ-EDLITE`). QL-800-series Editor Lite still undocumented (BR-HW07) | status-and-transports §3 |
| Q-12 | **Answered** [M] and decided (D4-FEED): continuous margin 35–1500 dots, set by command; die-cut margin 0 with fixed length offsets | models-and-media §6.4 |
| Q-13 | **Answered** [M] for every documented die-cut media (length, printable height, offsets). Gap sensing is not described. Exceptions BR-C05, BR-C20 | models-and-media §6.3 |
| Q-14 | **Partly answered**: reference media found for 25 of 28 identifiers by name correspondence (BR-Q02); DK product codes are absent from the raster references; DK-22251 identified as the 62 mm black/red roll (supplementary); `18` and `39x90` undocumented; `62red` geometry undocumented | models-and-media §3 |
| Q-15 | **Answered** [M]: job structure, per-page control codes and multi-page sequence per family. Command order is not stated as mandatory; editorial defects BR-C08 to BR-C11 | raster-protocol §1, §9 |

## 6. Coverage summary

### 6.1 Models (19)

| Coverage | Identifiers | Notes |
|---|---|---|
| **Fully documented** (10) | `QL-500`, `QL-550`, `QL-580N`, `QL-650TD`, `QL-700`, `QL-1050`, `QL-1060N`, `QL-800`, `QL-810W`, `QL-820NWB` | Every area is documented. BR-C03 (orientation) applies to all models. V6-model findings BR-C07, BR-C11, BR-C15 and BR-C19 still need hardware |
| **Partially documented** (8) | `QL-560` (BR-C14), `QL-570` (BR-C13), `QL-600`, `QL-710W`, `QL-720NW` (BR-C01), `QL-1100`, `QL-1110NWB`, `QL-1115NWB` (BR-C02, BR-C06, BR-Q03) | Usable once the named conflicts are resolved |
| **Undocumented / ambiguous** (1) | `QL-1100NWB` | BR-Q01 |

### 6.2 Media (28)

| Coverage | Identifiers | Notes |
|---|---|---|
| **Fully documented** for every family that lists them (17) | `12`, `29`, `38`, `50`, `54`, `102`, `103`, `17x54`, `17x87`, `29x42`, `29x90`, `39x48`, `52x29`, `54x29`, `d12`, `d24`, `d58` | Per-model availability varies (models-and-media §4) |
| **Partially documented** (8) | `62`, `62x29`, `62x100` (consistent on all 720-pin families and V6-1296; inconsistent on QL-1100, BR-C02); `23x23` (BR-C04); `60x86` (BR-C18); `102x51` (BR-C05); `102x152` (BR-C17); `103x164` (BR-C20, BR-Q03) | Tusj-relevant `62` and `62x29` are fully documented for QL-700 and QL-820NWB |
| **Undocumented / ambiguous** (3) | `18`, `39x90`, `62red` | BR-Q02, BR-Q04 |

### 6.3 Remaining blockers

See §7. **No core SDK blocker remains.**

## 7. Gap classification

Unresolved model-specific questions do not block the protocol-independent core SDK: driver and
transport contracts, the registry, the media and capability model, connection parsing, print
options, outcomes and exceptions.

### 7.1 Core SDK implementation blockers

**None.** Every decision the core needs from #4 has been made: the three compression settings
(D4-CMP), the outcome semantics (D4-PRT, D4-SENT), the configurable port default (D4-9100),
the optional device-file status (D4-DEV) and provenance (D4-PV). The core must still represent
*supported / unsupported / unknown* (AGENTS.md §9), which the conflicts below depend on.

### 7.2 Individual model or media implementation blockers

These block only the named model or media in the Brother driver. Until each is resolved, the
item is reported as unsupported or unknown (D4-CONF).

| Gap | Blocks | Unblocked by |
|---|---|---|
| BR-C01 | Raster encoding for QL-600, QL-710W, QL-720NW | BR-HW01 on one of those models |
| BR-C02 | `62`, `62x29`, `62x100` on QL-1115NWB | Hardware on a QL-1100-family unit, or a corrected Brother document. *#29:* resolved for QL-1100 and QL-1110NWB by D29-OEM; QL-1115NWB is not in the dataset |
| BR-Q03 | `103x164` disposition on QL-1115NWB | Maintainer visual check of QL1100 p.20/p.24 |
| BR-C14 | Cut every *n* and cut at end on QL-560 | Hardware, or treat as unsupported |
| BR-C13 | Compression on QL-570 (and the serial/LAN wording for QL-580N/1060N) | Not blocking under *preferred* (falls back to uncompressed); *required* is rejected while unknown |
| BR-C07 | Die-cut margin value on V6 models, **including QL-700 with `62x29`** (a Tusj target). *Resolved for implementation by D35-FEED (#35): 0, from 50 driver observations [B]; die-cut jobs are encoded* | BR-HW10 as integration testing |
| BR-C15 | Wrong-media detection on V6 models (QL-700). *#46: observed on QL-700 (BR-HW03-WRONGMEDIA), decoded as `replace_media` for QL-700 only* | BR-HW03 on the other V6 models |
| BR-C05, BR-C17, BR-C18, BR-C20 | Preview feed or media-match check for `102x51`, `102x152`, `60x86`, `103x164` on the families named | Hardware, or keep the documented value per family. *#29:* the documented value is kept per family; the drivers reproduce the printable geometry of `102x51` and `103x164` [B]. *#35 (D35-LEN):* print information sends the nominal 152 and 86, as the drivers do; the status media-match check is unaffected and stays open |
| BR-Q01 | `QL-1100NWB` (D4-1100NWB) | New evidence only |
| BR-Q02 | `18` and `39x90` | Maintainer decision or new evidence. The correspondence of every documented identifier is approved (D29-Q02) |
| BR-Q04 | `62red` on QL-800/810W/820NWB | BR-HW04 |
| BR-Q05 | Disposition rule for undocumented model + media pairs | **Decided (D7-Q05)**. Per-pair dispositions with all 28 media identifiers are implemented for QL-700 and QL-820NWB (#19) and the 10 other black-box models (#29) |
| BR-C26 | 103 mm on QL-1050/1060N | A Brother document that identifies 103 mm media for the V6-1296 models. BR-C22 to BR-C25 are resolved by D29-OEM ([models-and-media.md §9.4](model-and-media-investigation.md#94-raster-geometry-from-the-driver-output)) |
| ~~Encoder (#23)~~ | ~~Jobs for QL-550 (no `ESC i K`) and auto cut on QL-650TD (no `ESC i A`)~~. **Resolved in #31** (architecture decision 52): a command the reference does not define is not sent; auto cut after every label needs neither, other intervals and QL-550 cut-at-end-only are rejected | None. What the cutter physically does stays BR-HW05; QL-650TD cut at end on early firmware is not detectable |

### 7.3 Hardware verification requirements

BR-HW01 to BR-HW11 (§3), all retained. **BR-HW01** gates the choice of a production raster
orientation for every model (D4-ORI); the #23 encoder tests its expected bytes only under named
hypotheses. The orientation is decided by D27-ORI: `H-RLM` is the implementation rule, with
the OEM driver's raster output as the reference; the 62 mm QL-820NWB prints (D25-ORI) are
consistent with it. Further prints are integration tests. **BR-HW06** sets the exact `printed` rule (D4-PRT). Without it, USB jobs
report `sent` or `unknown`. The others confirm individual behaviours.

### 7.4 Optional future improvements

| Item | Notes |
|---|---|
| Device-file status (Q-09, BR-HW09) | Optional (D4-DEV) |
| Network status query (TC-ST-10, BR-HW08) | Undocumented; optional |
| 600 dpi high-resolution mode (BR-Q06, BR-C06) | Tusj does not use it |
| Two-colour black/red output (TC-IM-09) | QL-800 series only. Black-only printing on `62red` is a separate requirement (BR-Q04) |
| Model check through status bytes 3–4 (BR-Q16) | Optional safety check |
| Non-blocking implementation defaults: never emit PackBits `80h` (BR-Q08); tolerant status decoding (BR-Q15); automatic notification left on (BR-Q17); cut-at-end semantics (BR-Q10); multi-page USB pacing (BR-Q11); minimum length vs feed (BR-Q07) | The proposals in this document are the defaults. Hardware results (BR-HW05, BR-HW06, BR-HW10) refine them |
| ESC/P, P-touch Template, TD-4 references | Registered only |
| Serial transport | Out of scope for v0.1.0 |
