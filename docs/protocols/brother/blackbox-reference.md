# Brother QL black-box reference dataset: review

*Issue [#27](https://github.com/eiaro/prent/issues/27), 2026-12-06.* Review by the agent. The
decisions in §10 await the maintainer. The dataset keeps `review_required: true`; only the
maintainer may remove it.

The evidence tags are those of [README.md](README.md#evidence-classes). This review adds
**[B]**: an observation of what an official Brother driver emits, made in Prent's black-box
laboratory. [B] is evidence about driver output. It is not a manufacturer specification [M],
and it is not hardware verification [H]: no printer was involved.

Serves: BR-HW01, BR-C02, BR-C03, BR-C04; TC-IM-13, TC-PJ-01, TC-PJ-02, TC-PJ-07, TC-MD-02.

## 1. The dataset

| Item | Value |
|---|---|
| Fixture | `tests/fixtures/brother_ql/blackbox/observations.json` |
| Reference ID | `PRENT-LAB-BB1` ([protocol-references.md](../../protocol-references.md#black-box-reference-dataset)) |
| Schema version | 1 |
| Size, SHA-256 | 281 691 bytes, `69b4b23557b8cabd015fd93c70d1c5669c168b43cf2f57ccfdb425318032fddf` |
| Producer | Prent's private black-box laboratory `prent-lab` (§2) |
| Subject | 12 official Brother Linux driver sets: QL-550, QL-570, QL-580N, QL-650TD, QL-700, QL-1050, QL-1060N, QL-800, QL-810W, QL-820NWB, QL-1100, QL-1110NWB |
| Laboratory totals (reported, not in the export) | 671 captures: 624 conformant observations, 27 characterized driver deviations, 20 diagnostic captures; 3 further test combinations the drivers do not expose |
| Exported | The 624 conformant observations: 417 baseline, 153 functional, 54 multipage |
| Distinct capture digests | 350 (238 baseline, 81 functional, 31 multipage): several driver sets emit byte-identical streams (§4) |
| `note` | "Observed driver geometry, not a hardware specification. No requirement to reproduce padding or driver defects." |

The export contains no raw capture, no command stream, no driver binary and no extracted
driver code. Captures and input images appear only as SHA-256 digests; everything else is a
dot count, a name or a short label.

## 2. Provenance and regeneration

The laboratory is not kept in Git. Its captures, installed drivers and analysis environment
stay private and are not committed here, and neither are complete reference command streams
(provenance record of 2026-12-06,
[provenance.md](../../provenance.md#records)).

The maintainer regenerates the dataset in the laboratory with:

```sh
make reference
```

which writes `exports/prent-ci/observations.json`. To replace the fixture:

1. Copy that file over `tests/fixtures/brother_ql/blackbox/observations.json`, byte for byte.
   Fixtures are excluded from line-ending conversion (`.gitattributes`).
2. Check that it holds only the schema fields of §3. The loader
   (`tests/support/brother_ql_blackbox.py`) rejects any other key, any evidence other than `B`
   and any `hardware_verified: true`. A file with captures, command streams or driver data must
   not be committed (provenance decision 3).
3. Run `uv run pytest tests/protocol/test_brother_ql_blackbox.py`.
   `test_fixture_is_the_reviewed_file` fails on purpose: the file is no longer the reviewed one.
4. Review every changed observation against this document. Update §4 to §8 and §12, the
   expected totals and conflicts in `tests/protocol/test_brother_ql_blackbox.py`,
   `FIXTURE_SHA256` in `tests/support/brother_ql_blackbox.py`, and the dataset entries in
   `protocol-references.md` and `provenance.md`.
5. Keep `review_required: true` unless the maintainer approves its removal. A test checks it.
6. A new `schema_version` needs the loader and §3 updated first.

## 3. Schema and interpretation

| Section | Fields |
|---|---|
| all | `model`, `capture_sha256`, `evidence` (`B`), `hardware_verified` (`false`) |
| `baseline_observations` | `media`, `pattern` (`T01`–`T03`), `input_png_sha256`, `head_pins`, `first_active_bit`, `last_active_bit`, `active_width`, `active_height`, `observed_orientation` |
| `functional_observations` | `media` (always `62X1`), `pattern`, `profile` (`compressed`, `feed-10mm`, `mirror`, `no-cut`, `quality`), `observed_compression` (`0` or `2`), `raster_relationship` (`unchanged`, `horizontal-mirror`) |
| `multipage_observations` | `case` (`M01`–`M06`), `observed_sequence` (`ABC`, `AAA`, `AABBCC`) |

The export does not define its coordinates. The review adopts three assumptions. Each one is
named where it is used and needs the laboratory's confirmation (BR-Q18):

- **A1. Bit positions are raster positions.** Positions count along the uncompressed raster
  line in transmission order; position 0 is the most significant bit of the first data byte.
  They are positions in the *data*, not on the print head (D27-BITPOS). A1 is adopted because
  it is the only reading consistent with Prent's [H] result on QL-820NWB: with the opposite
  reading, the drivers would put logical column 0 at the first-byte end, which the `H-LFM`
  label disproved (F mirrored).
- **A2. `mirror-horizontal` means column 0 of the input image is at `last_active_bit`.** Every
  baseline observation has this value.
- **A3. Names.** Media names are the drivers' page names. They are mapped to Prent identifiers
  by name correspondence [D] (BR-Q02): `12X1`…`103X1` → `12`…`103`, `12Dia`/`24Dia`/`58Dia` →
  `d12`/`d24`/`d58`, die-cut names unchanged. `90X1` and `38x90` have no identifier; `38x90` is
  **not** read as `39x90`. Model names `QL700`, `QL800`, `QL810W` and `QL820NWB` are read as
  the hyphenated Prent identifiers.

Not inferable from the export: what each multipage case submits (A4), and the parameter
values behind the functional profiles, for example the feed amount of `feed-10mm` (A5).

## 4. Validation

Executed by `tests/protocol/test_brother_ql_blackbox.py`. All checks pass.

| Check | Result |
|---|---|
| Structure | Every record has exactly its section's keys, `evidence` `B`, `hardware_verified` `false`, 64-digit lowercase SHA-256 digests, and only the values listed in §3 |
| Counts | 417 + 153 + 54 = 624 |
| Uniqueness | No duplicate (model, media, pattern), (model, profile, pattern) or (model, case) |
| Completeness | Continuous pages have T01–T03, die-cut pages T01. Every functional (model, profile) has T01–T03. Every media documented for a model ([models-and-media.md §4](models-and-media.md#4-supported-model-and-media-combinations)) is observed for that model. `mirror`, `no-cut` and `quality` are observed on all 12 driver sets |
| Internal consistency | `head_pins` is the family's head width (720 or 1296); `0 ≤ first ≤ last < head_pins`; `last − first + 1 = active_width`. Compression 2 exactly for `compressed`, `horizontal-mirror` exactly for `mirror`. Identical capture digests always carry identical observed values. Each input image belongs to one page and pattern |

Findings about the export, none of which invalidates an observation:

| ID | Finding |
|---|---|
| V-1 | Four model names lack the hyphen (`QL700`, `QL800`, `QL810W`, `QL820NWB`). Normalised by A3 |
| V-2 | Media are driver page names, not Prent identifiers. Mapped by A3 |
| V-3 | Bit numbering and the orientation label are undefined (A1, A2; BR-Q18) |
| V-4 | Multipage cases are not described: copy counts, page count and collation are absent (A4) |
| V-5 | Functional profiles carry no parameter values (A5) |
| V-6 | Driver package names and versions are not in the export. Several driver sets emit byte-identical captures: QL-800, QL-810W and QL-820NWB for every baseline page; QL-1050, QL-1060N, QL-1100 and QL-1110NWB for 30 of their baseline observations each. [B] from one of these driver sets is therefore **not independent** evidence from another |
| V-7 | The four 103 mm inputs differ between the V6-1296 and R100-1296 driver sets, because their printable widths differ (1164 and 1200 dots) |

## 5. Dispositions

Each observation has exactly one disposition, computed by `review()` in
`tests/support/brother_ql_blackbox.py` and checked by the tests:

| Disposition | Meaning |
|---|---|
| **applicable** | Concerns behaviour Prent implements, agrees with it, and a regression test checks it |
| **conflicting** | Contradicts a documented value [M] or a recorded Prent decision. Recorded, never resolved by choosing a side (D4-CONF) |
| **deferred** | Consistent with the documentation, but about a model, media or feature Prent does not implement yet. Kept for later work; not a support claim |
| **excluded** | Never a basis for Prent behaviour: outside Prent's scope, or a driver offering that no reference documents (D27-NOINFER) |

| Reason | Disposition | Rule |
|---|---|---|
| `A-GEOMETRY` | applicable | Implemented model and media; geometry reproduced by Prent (§11) |
| `A-RASTER-INVARIANT` | applicable | `no-cut` or `feed-10mm` on QL-700 or QL-820NWB: the option changes no raster line, in the drivers or in Prent |
| `C-D25-MARGIN` | conflicting | QL-820NWB, documented asymmetric layout: the drivers' margin side contradicts D25-ORI (BR-C21) |
| `C-PINS` | conflicting | The print area matches the documented pin layout in neither direction |
| `C-LENGTH` | conflicting | Die-cut printable length differs from the documented one |
| `D-NOT-IMPLEMENTED` | deferred | Documented and consistent; model or media not implemented |
| `D-COMPRESSION` | deferred | TIFF compression: Prent never compresses (P25-CMP, D4-CMP) |
| `D-QUALITY` | deferred | Print-quality priority: not implemented |
| `D-MULTIPAGE` | deferred | Multi-page and copies: Prent encodes single pages only |
| `X-NO-IDENTIFIER` | excluded | Page with no compatibility identifier (`90X1`, `38x90`) |
| `X-UNDOCUMENTED` | excluded | Page the model's reference does not list for it |
| `X-MIRROR` | excluded | Mirror printing: an image transformation, not a printer function (§8) |

### 5.1 Totals (all 624)

| Disposition | Baseline | Functional | Multipage | Total |
|---|---|---|---|---|
| applicable | 23 | 12 | 0 | **35** |
| conflicting | 60 | 0 | 0 | **60** |
| deferred | 306 | 105 | 54 | **465** |
| excluded | 28 | 36 | 0 | **64** |
| **Total** | **417** | **153** | **54** | **624** |

One observation, QL-820NWB `29x42`, has two conflict reasons (`C-LENGTH` and `C-D25-MARGIN`).
Reason totals: 23 `A-GEOMETRY`, 12 `A-RASTER-INVARIANT`, 24 `C-D25-MARGIN`, 27 `C-PINS`,
10 `C-LENGTH`, 306 + 48 `D-NOT-IMPLEMENTED`, 21 `D-COMPRESSION`, 36 `D-QUALITY`, 54
`D-MULTIPAGE`, 18 `X-NO-IDENTIFIER`, 10 `X-UNDOCUMENTED`, 36 `X-MIRROR`.

### 5.2 Baseline (417)

Counts are observations. Continuous pages carry three patterns each, die-cut pages one.

| Disposition (reason) | Models | Pages | Count |
|---|---|---|---|
| applicable (`A-GEOMETRY`) | QL-700 | `12X1` `29X1` `38X1` `50X1` `54X1` `62X1` (×3), `62x29` | 19 |
| applicable (`A-GEOMETRY`) | QL-820NWB | `62X1` (×3), `62x29` | 4 |
| conflicting (`C-D25-MARGIN`) | QL-820NWB | `12X1` `29X1` `38X1` `50X1` `54X1` (×3); `12Dia` `17x54` `17x87` `23x23` `24Dia` `29x90` `39x48` `52x29` | 23 |
| conflicting (`C-LENGTH`, `C-D25-MARGIN`) | QL-820NWB | `29x42` | 1 |
| conflicting (`C-PINS`, BR-C22) | QL-800, QL-810W, QL-820NWB | `54x29` | 3 |
| conflicting (`C-LENGTH`, BR-C23) | QL-800, QL-810W, QL-820NWB, QL-1100, QL-1110NWB | `60x86` | 5 |
| conflicting (`C-LENGTH`, BR-C24) | QL-800, QL-810W, QL-1100, QL-1110NWB | `29x42` | 4 |
| conflicting (`C-PINS`, BR-C25) | QL-1050, QL-1060N, QL-1100, QL-1110NWB | `102X1` (×3) | 12 |
| conflicting (`C-PINS`, BR-C02) | QL-1100, QL-1110NWB | `62X1` (×3), `62x29`, `62x100` | 10 |
| conflicting (`C-PINS`, BR-C04) | QL-1100, QL-1110NWB | `23x23` | 2 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-550, QL-570, QL-580N, QL-650TD, QL-800, QL-810W | each: the 6 continuous pages (×3) and 11 die-cut pages `12Dia` `17x54` `17x87` `23x23` `24Dia` `29x90` `39x48` `52x29` `58Dia` `62x29` `62x100` | 6 × 29 = 174 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-1050, QL-1060N | each: the 6 continuous pages (×3) and `12Dia` `17x54` `17x87` `23x23` `24Dia` `29x90` `39x48` `52x29` `58Dia` `62x29` `62x100` `102x51` `102x152` | 2 × 31 = 62 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-1100, QL-1110NWB | each: `12X1` `29X1` `38X1` `50X1` `54X1` `103X1` (×3) and `12Dia` `17x54` `17x87` `24Dia` `29x90` `39x48` `52x29` `58Dia` `102x51` `102x152` `103x164` | 2 × 29 = 58 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-700 | `12Dia` `17x54` `17x87` `23x23` `24Dia` `29x90` `39x48` `52x29` `58Dia` `62x100` | 10 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-820NWB | `58Dia` `62x100` | 2 |
| excluded (`X-NO-IDENTIFIER`) | all 12 | `38x90` | 12 |
| excluded (`X-NO-IDENTIFIER`) | QL-1050, QL-1060N | `90X1` (×3) | 6 |
| excluded (`X-UNDOCUMENTED`) | QL-1050, QL-1060N | `103X1` (×3), `103x164` | 8 |
| excluded (`X-UNDOCUMENTED`) | QL-700 | `29x42`, `60x86` | 2 |
| **Total** | | | **417** |

### 5.3 Functional (153) and multipage (54)

| Disposition (reason) | Models | Profile or case | Count |
|---|---|---|---|
| applicable (`A-RASTER-INVARIANT`) | QL-700, QL-820NWB | `no-cut`, `feed-10mm` (×3 patterns) | 12 |
| deferred (`D-NOT-IMPLEMENTED`) | the other 10 | `no-cut` (×3) | 30 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-800, QL-810W, QL-1050, QL-1060N, QL-1100, QL-1110NWB | `feed-10mm` (×3) | 18 |
| deferred (`D-COMPRESSION`) | QL-580N, QL-810W, QL-820NWB, QL-1050, QL-1060N, QL-1100, QL-1110NWB | `compressed` (×3) | 21 |
| deferred (`D-QUALITY`) | all 12 | `quality` (×3) | 36 |
| excluded (`X-MIRROR`) | all 12 | `mirror` (×3) | 36 |
| deferred (`D-MULTIPAGE`) | per §8.2 | `M01`–`M06` | 54 |
| **Total** | | | **207** |

## 6. Geometry reconciliation

Of the 389 baseline observations of documented pages, 362 put the print area exactly on the
documented pin layout: 311 with Brother's "right" margin at raster bit 0 and 51 on symmetric
layouts. **None** has Brother's "left" margin at bit 0. The other 27 match the documented layout
in neither direction (`C-PINS`). Ten die-cut observations differ in printable length
(`C-LENGTH`). Every observed width equals the documented printable width except on `54x29` and
`102X1`. Continuous output is exactly as long as the input (800, 832 or 1000 lines): no padding
to a fixed length is observed.

Discrepancies with the documentation (findings BR-C21 to BR-C25 are new; BR-C02 and BR-C04
receive [B] evidence, [findings.md §1](findings.md#1-conflicts-and-defects-in-the-references)):

| Finding | Where | Documented [M] (left / print / right; length) | Observed [B] (bit 0 margin / width / far margin; length) |
|---|---|---|---|
| BR-C21 | Every documented asymmetric layout, all 12 driver sets | "left" margin at the first byte derived for QL-820NWB (D25-ORI [D]); other models open | "right" margin at bit 0 in all 311 asymmetric cases (§7) |
| BR-C22 | `54x29`, QL-800 family | 59 / 602 / 59 | 70 / 596 / 54 |
| BR-C23 | `60x86`, QL-800 and QL-1100 families | length 954 | length 944 (widths agree: 24/672/24 and 68 at bit 0 on the 1296-pin head) |
| BR-C24 | `29x42`, QL-800 and QL-1100 families | length 425 | length 426 |
| BR-C25 | `102` continuous, QL-1050/1060N and QL-1100/1110NWB | 76 / 1164 / 56 | 74 / 1146 / 76: 18 dots narrower, on the bit-0 side |
| BR-C02 | `62`, `62x29`, `62x100`, QL-1100 family | 544 / 696 / 44 (`62`) and 554 / 696 / 56 (die-cut): neither sums to 1296 | 56 / 696 / 544, the V6-1296 layout, in captures byte-identical to the QL-1050 driver's (V-6) |
| BR-C04 | `23x23`, QL-1100 family | 975 / 236 / 85 | 84 / 236 / 976, the V6-1296 layout, in captures byte-identical to the QL-1050 driver's |

No value is changed to match the drivers. BR-C22 to BR-C25 concern media that Prent does not
implement. BR-C02 and BR-C04 stay open: [B] suggests the V6-1296 values, but because the QL-1100
drivers emit the QL-1050 drivers' bytes, [B] is not independent of V6 (BR-Q20).

Excluded pages, recorded only: the V6-1296 drivers offer `103X1` and `103x164` with the 102 mm
layout (1164 dots wide), which V6 does not document; the QL-700 driver offers `29x42`
(306 dots, length 426) and `60x86` (672 dots, length 944), which V6 does not list; `90X1` has
125 / 1026 / 145; `38x90` has the `38` continuous layout with length 991. None of this makes a
combination supported (D7-Q05, D27-NOINFER).

## 7. Orientation: reassessment of issue #25

| Component (BR-HW01) | QL-820NWB: Prent hardware [H] | QL-820NWB: drivers [B] (A1, A2) | Other models [B] |
|---|---|---|---|
| Feed order (O1) | Raster line 0 first [H] | Not observable | Not observable |
| Column 0 end (`y`) | `L`: last-byte end [H] | `L` | `L`, all 12 driver sets |
| Bit order (`z`) | `M`: MSB first [H] | `M` (`L` would break the contiguous ranges on non-byte boundaries) | `M`, all 12 |
| Margin at the first byte (`x`) | `L`, **derived [D]** from D25-MECH; not printed | **`R`** on every asymmetric layout | `R`, all 12 |

The drivers agree with everything QL-820NWB has printed. They contradict the one component
that was derived, not printed: the margin side.

Under A1 the drivers put Brother's "right" margin at the first data byte. On `29` mm tape, for
example, they fill positions 6 to 311 of 720, while `H-LLM` fills 408 to 713. Prent's
QL-820NWB labels show that the first byte drives the right-hand end of the head in the
reading position [H]. So the drivers print narrow media at the right-hand end in the reading
position, while D25-MECH puts the roll's reference edge on the left there. The three readings
cannot all be true:

1. **A1 is wrong.** Then the margin side would agree with D25-MECH, but the column-0 end would
   contradict the `H-LFM` label [H]. A1 is therefore kept until the laboratory says otherwise.
2. **The D25-MECH consequence is wrong.** It depends on the registration side, the exit face
   and how the label is turned to the reading position. Any one of them would flip it. The
   §2.3.5 raster-line figure (first byte next to the right-margin label, BR-C03) and the [X]
   reports recorded in issue #25 point the same way as the drivers.
3. **Every official driver prints asymmetric media off the tape.** That is implausible for 12
   driver sets and every narrow media, but driver output is still not a print.

**Conclusion.** The print-verified part of D25-ORI stands: `H-LLM` is correct on 62 mm
continuous tape [H], and on every symmetric layout `H-LLM` and `H-RLM` give the same bytes. The
mechanically derived margin letter is **contradicted by [B]**; on every asymmetric medium only
`H-RLM` reproduces the drivers. This is recorded as BR-C21 and left for the maintainer
(BR-Q19). It is not resolved by changing code: the encoder still has no default orientation,
no driver applies `H-LLM`, and nothing Prent ships encodes an asymmetric medium for QL-820NWB.
The narrow-media print `BR-HW01-ALN-1` decides the conflict. It was a future validation task;
it is now needed before any asymmetric QL-820NWB media is encoded in production.

**QL-700.** [B] reproduces only under `H-RLM` as well, on every asymmetric medium. QL-700 has no
[H] result, so this is [B] input to BR-HW01, not an orientation decision.

**Raster bits and head pins (D27-BITPOS).** A [B] position is a raster position. Which physical
pin it drives, and which tape edge that is, is [H] or [D] only. The review keeps those layers
apart: the tests compare positions in the raster data; physical sides appear only in [H] records.

## 8. Functional profiles and multi-page cases

### 8.1 Functional (62 mm continuous)

| Profile | Observed [B] | Prent | Disposition |
|---|---|---|---|
| `no-cut` | Raster unchanged, compression 0, all 12 | `NO_CUT` changes only `ESC i M`/`A`/`K` | applicable on QL-700, QL-820NWB; deferred on 10 |
| `feed-10mm` | Raster unchanged, 8 driver sets (not QL-550/570/580N/650TD) | `margin_dots` changes only `ESC i d`; tested with 118 dots, an independent conversion of 10 mm (A5) | applicable on QL-700, QL-820NWB; deferred on 6 |
| `compressed` | Mode 2; decompressed raster unchanged; 7 driver sets | Not implemented (P25-CMP) | deferred |
| `quality` | Raster unchanged, all 12 | No print-quality option | deferred |
| `mirror` | Raster mirrored relative to the baseline, all 12 | Not offered: an image transformation the caller can apply to the image (AGENTS.md §12) | excluded |

The drivers offer `compressed` exactly on the models whose reference documents TIFF compression
on every interface ([raster-protocol.md §4.3](raster-protocol.md#43-compression-support-per-model-q-07)).
They do not offer it on QL-570 (BR-C13) or QL-650TD (serial only). A missing driver option is
not evidence about the hardware (D27-NOINFER): BR-C13 stays open.

### 8.2 Multi-page

| Case | Sequence | Driver sets | Count |
|---|---|---|---|
| `M01` | `AAA` | QL-550, QL-570, QL-580N, QL-650TD | 4 |
| `M02` | `ABC` | all 12 | 12 |
| `M03` | `ABC` | all except QL-550, QL-650TD | 10 |
| `M04` | `ABC` | all except QL-550 | 11 |
| `M05` | `ABC` | all 12 | 12 |
| `M06` | `AABBCC` | QL-700, QL-1050, QL-1060N, QL-1100, QL-1110NWB | 5 |

All 54 are deferred: Prent encodes single pages only. What each case submits is not exported
(V-4), and a case that is missing for a driver set may be one of the 27 characterized
deviations, which are not exported either. The sequences constrain no Prent behaviour until
multi-page encoding exists. Copies then follow D27-COPY, not the drivers' expansion.

## 9. Design decisions given with issue #27

Given by the maintainer with the issue #27 assignment, 2026-12-06, for the Brother QL work that
follows. Recorded in [findings.md §0](findings.md#0-maintainer-decisions-2026-12-05).

| Ref | Decision |
|---|---|
| D27-COPY | Copies are explicit raster repetition. Each unique image is rasterized once and its raster data reused for later copies. Inconsistent Brother/CUPS copy expansion is not reproduced |
| D27-NOFEED | Destructive legacy feed behaviour is not reproduced |
| D27-NOPAD | Unnecessary fixed-length legacy padding is not reproduced |
| D27-NOPAGE | CUPS page-size restrictions are not inherited |
| D27-NOREDUNDANT | Redundant commands are not sent just for byte-for-byte equivalence with a driver |
| D27-BITPOS | Observed raster bit positions are kept distinct from physical print-head positions |
| D27-NOINFER | A hardware capability is not inferred, either way, from options a CUPS driver lacks |

## 10. Decisions requiring maintainer approval

| Ref | Question | Recommendation |
|---|---|---|
| BR-Q19 | D25-ORI's derived margin letter (`L`) is contradicted by [B] (BR-C21). Suspend it, so that `H-LLM` is approved only where print-verified (symmetric layouts on QL-820NWB) until `BR-HW01-ALN-1` is printed? | Yes. Make `ALN-1` on 29 mm a prerequisite for encoding asymmetric QL-820NWB media, and send `H-RLM` first: [B], [X] and the §2.3.5 figure agree on it, so it is the least likely to heat pins with no tape beneath them |
| BR-Q18 | Confirm A1 and A2 with the laboratory, and add the definitions to the export schema | Required before [B] informs a production orientation |
| BR-Q20 | May [B] resolve the documentation conflicts BR-C02 and BR-C04 in favour of the V6-1296 values? | No, not alone: the QL-1100 drivers emit the QL-1050 drivers' bytes (V-6). Keep D4-CONF until a QL-1100-family print |
| BR-Q21 | Approve the [B] evidence class, the dispositions in §5 and the provenance record of the dataset (PV-05) | — |
| — | Removal of `review_required` from the dataset | Not proposed: BR-Q18 to BR-Q20 are open |

## 11. Regression tests

`tests/protocol/test_brother_ql_blackbox.py`, with the rules in
`tests/support/brother_ql_blackbox.py`. No test needs CUPS, a driver, a capture or a printer.

| Test | Covers |
|---|---|
| `test_fixture_is_the_reviewed_file`, `test_review_requirement_is_kept` | The reviewed file (SHA-256) and its `review_required` flag |
| Structure, uniqueness, completeness, consistency tests (§4) | All 624 observations; the loader's negative cases |
| `test_every_observation_has_one_disposition`, `test_reason_totals`, `test_conflicts_are_the_reviewed_ones` | §5 totals and the full conflict list; every observation is accounted for |
| `test_no_driver_puts_the_left_margin_at_bit_zero` | BR-C21 across all 389 documented baseline observations, against the documented pin tables |
| `test_documented_tables_match_the_prent_catalogue` | The review's documented values are those of Prent's catalogue for the implemented combinations |
| `test_prent_reproduces_observed_geometry` (38 cases) | The 23 applicable and 15 implemented QL-820NWB conflicting observations: an independently generated probe image is prepared and packed by Prent under all eight hypotheses; exactly the expected ones reproduce first bit, last bit, height and column-0 position |
| `test_production_encoder_reproduces_observed_geometry` (36 cases) | The same through `encode_prepared_image` (continuous media) |
| `test_d25_production_orientation_against_the_drivers` (19 cases) | `H-LLM` matches the drivers exactly on the symmetric QL-820NWB layouts; the conflict is pinned |
| `test_option_changes_control_codes_only` (12 cases) | `no-cut` and `feed-10mm`: Prent's cutter and margin settings change bytes, never a raster line, under all eight hypotheses |

The tests encode Prent's own input images; they never compare a fixture value with itself.
Deferred and excluded observations are only accounted for.

## 12. Coverage

Model coverage. "Implemented" means Prent's catalogue and encoder cover the model (#19, #23);
nothing is a support claim (D19-IDS).

| Model | Reference [M] | Documented media | [B] pages observed | Implemented in Prent | Hardware [H] |
|---|---|---|---|---|---|
| QL-550, QL-570, QL-580N, QL-650TD | V6 | 17 | 18 each (17 documented + `38x90`) | No | None |
| QL-700 | V6 | 17 | 20 (17 + `38x90`, `29x42`, `60x86`) | Yes: 7 media, continuous encoding | None |
| QL-1050, QL-1060N | V6 | 20 | 24 each (20 + `38x90`, `90X1`, `103X1`, `103x164`) | No | None |
| QL-800, QL-810W | QL800 | 20 | 21 each (20 + `38x90`) | No | None |
| QL-820NWB | QL800 | 20 | 21 (20 + `38x90`) | Yes: 7 media, continuous encoding | 62 mm continuous orientation (#25) |
| QL-1100, QL-1110NWB | QL1100 | 24 | 25 each (24 + `38x90`) | No | None |
| QL-500, QL-560, QL-600, QL-710W, QL-720NW, QL-1115NWB | as documented | as documented | Not in the dataset | No | None |
| QL-1100NWB | none | none | Not in the dataset | No | None |

Media coverage of the implemented combinations:

| Media | QL-700: [M] / [B] / Prent | QL-820NWB: [M] / [B] / Prent / [H] |
|---|---|---|
| `62` | Documented / consistent under `H-LLM` and `H-RLM` / encoded under an explicit hypothesis | Documented / consistent with `H-LLM` / encoded / print-verified with `H-LLM` |
| `12`, `29`, `38`, `50`, `54` | Documented / consistent under `H-RLM` only / encoded under an explicit hypothesis | Documented / **conflicts with `H-LLM`** (BR-C21) / encoded under an explicit hypothesis / not printed |
| `62x29` | Documented / consistent under `H-LLM` and `H-RLM` / prepared and packed; die-cut jobs not encoded (BR-C07) | Documented / consistent with `H-LLM` / prepared and packed; die-cut jobs not encoded / not printed |

Not in the dataset: `18`, `39x90`, `62red` and the two-colour profile (no driver page), and
600 dpi output.
