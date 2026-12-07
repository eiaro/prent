# Brother QL black-box reference dataset: review

> **Archived historical record.** This snapshot preserves the development record.
> See the [documentation index](../../README.md) for current behavior.

*Issue [#27](https://github.com/eiaro/prent/issues/27), 2026-12-06.* Reviewed by the agent.
Dispositions updated for the catalogue expansion of issue
[#29](https://github.com/eiaro/prent/issues/29) and maintainer decision D29-OEM (§13); the
observations are unchanged.
The maintainer decided BR-Q18 to BR-Q21 on 2026-12-06 (§10). PV-05 (driver licence review)
is still open. The dataset itself is unchanged and keeps `review_required: true`; only the
maintainer may remove that flag.

The evidence tags are those of [README.md](protocol-research-index.md#evidence-classes): [M] documented by the
manufacturer, [D] derived by Prent, [H] Prent hardware observation. **[B]** was approved with
this review (BR-Q21). It marks an observation of what an official Brother driver emits, made in
Prent's black-box laboratory. [B] is evidence about driver output. It is not a manufacturer
specification [M], and it is not hardware verification [H]: no printer was involved.

Serves: BR-HW01, BR-C02, BR-C03, BR-C04; TC-IM-13, TC-PJ-01, TC-PJ-02, TC-PJ-07, TC-MD-02.

## 1. The dataset

| Item | Value |
|---|---|
| Fixture | `tests/fixtures/brother_ql/blackbox/observations.json` |
| Reference ID | `PRENT-LAB-BB1` ([protocol-references.md](../../reference/protocol-references.md#black-box-reference-dataset)) |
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
stay private and are not committed here, and neither are complete reference command streams.
The provenance record was approved on 2026-12-06 (BR-Q21,
[provenance.md](../../provenance.md#records)). The licence review of the observed driver
packages is still open (PV-05): **this review does not establish licence compliance.**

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

**Coordinates, confirmed by the laboratory (BR-Q18, resolved 2026-12-06).** The schema itself
does not define them:

- **A1. Bit positions are raster positions.** Positions count along the uncompressed raster
  line in transmission order; position 0 is the most significant bit of the first data byte.
  They are positions in the *data*, not on the print head (D27-BITPOS). The laboratory checked
  its decoder empirically with Pillow, `Image.frombytes("1", (16, 1), raw)`, reading the
  bounding box (`getbbox()`) of three two-byte lines:

  | Raw bytes | Bounding box | Meaning |
  |---|---|---|
  | `80 00` | `(0, 0, 1, 1)` | MSB of byte 0 is position 0 |
  | `01 00` | `(7, 0, 8, 1)` | LSB of byte 0 is position 7 |
  | `00 80` | `(8, 0, 9, 1)` | MSB of byte 1 is position 8 |

  `test_bit_numbering_is_the_laboratory_decoders` repeats this check, so the tests count
  positions the same way as the laboratory.
- **A2. Horizontal mirroring** reverses the image columns and keeps the raster row order. So
  `mirror-horizontal` puts column 0 of the input image at `last_active_bit`. Every baseline
  observation has this value.

**Names (A3), a correspondence [D], not confirmed by the export.** Media names are the drivers'
page names. They are mapped to Prent identifiers by name correspondence (BR-Q02): `12X1`…`103X1`
become `12`…`103`, `12Dia`/`24Dia`/`58Dia` become `d12`/`d24`/`d58`, and die-cut names are
unchanged. `90X1` and `38x90` have no identifier yet; `38x90` is **not** read as `39x90`. Model
names `QL700`, `QL800`, `QL810W` and `QL820NWB` are read as the hyphenated Prent identifiers.

Not inferable from the export: what each multipage case submits (A4), and the parameter
values behind the functional profiles, for example the feed amount of `feed-10mm` (A5).

## 4. Validation

Executed by `tests/protocol/test_brother_ql_blackbox.py`. All checks pass.

| Check | Result |
|---|---|
| Structure | Every record has exactly its section's keys, `evidence` `B`, `hardware_verified` `false`, 64-digit lowercase SHA-256 digests, and only the values listed in §3 |
| Counts | 417 + 153 + 54 = 624 |
| Uniqueness | No duplicate (model, media, pattern), (model, profile, pattern) or (model, case) |
| Completeness | Continuous pages have T01–T03, die-cut pages T01. Every functional (model, profile) has T01–T03. Every media documented for a model ([models-and-media.md §4](model-and-media-investigation.md#4-supported-model-and-media-combinations)) is observed for that model. `mirror`, `no-cut` and `quality` are observed on all 12 driver sets |
| Internal consistency | `head_pins` is the family's head width (720 or 1296); `0 ≤ first ≤ last < head_pins`; `last − first + 1 = active_width`. Compression 2 exactly for `compressed`, `horizontal-mirror` exactly for `mirror`. Identical capture digests always carry identical observed values. Each input image belongs to one page and pattern |

Findings about the export, none of which invalidates an observation:

| ID | Finding |
|---|---|
| V-1 | Four model names lack the hyphen (`QL700`, `QL800`, `QL810W`, `QL820NWB`). Normalised by A3 |
| V-2 | Media are driver page names, not Prent identifiers. Mapped by A3 |
| V-3 | The schema does not define bit numbering or the orientation label. **Resolved** by the laboratory's confirmation of A1 and A2 (BR-Q18). Adding the definitions to a later schema version is still advisable |
| V-4 | Multipage cases are not described: copy counts, page count and collation are absent (A4) |
| V-5 | Functional profiles carry no parameter values (A5) |
| V-6 | Driver package names and versions are not in the export. Several driver sets emit byte-identical captures: QL-800, QL-810W and QL-820NWB for every baseline page; QL-1050, QL-1060N, QL-1100 and QL-1110NWB for 30 of their baseline observations each. [B] from one of these driver sets is therefore **not independent** evidence from another |
| V-7 | The four 103 mm inputs differ between the V6-1296 and R100-1296 driver sets, because the drivers' printable widths differ (1164 and 1200 dots) |

## 5. Dispositions

Each observation has exactly one disposition. `review()` in
`tests/support/brother_ql_blackbox.py` computes it, and the tests check the result. The method
was approved by the maintainer (BR-Q21), with one change: a page is no longer excluded only
because it lacks a Prent identifier or is missing from the model's reference. Such pages are
deferred, or conflicting where the documentation contradicts them.

| Disposition | Meaning |
|---|---|
| **applicable** | Concerns behaviour Prent implements, agrees with it, and a regression test checks it |
| **conflicting** | Contradicts a documented value [M] or a recorded Prent decision, and no decision resolves it. Recorded, never resolved by choosing a side without a decision (D4-CONF). None after D29-OEM |
| **deferred** | Not contradicted, but about a model, media, identifier or feature Prent does not implement or document yet. Kept for later work; not a support claim |
| **excluded** | Never a basis for Prent behaviour, because it lies outside Prent's scope as a printer SDK |

| Reason | Disposition | Rule |
|---|---|---|
| `A-GEOMETRY` | applicable | Implemented model and media; Prent reproduces the geometry under the implementation rule `H-RLM` (D27-ORI, §11) |
| `A-GEOMETRY-OEM` | applicable | As `A-GEOMETRY`, for a documented media whose raster geometry differs from the documentation: Prent takes it from the drivers' consistent output (D29-OEM). The discrepancy stays on record (`discrepancies()`, §6) |
| `A-RASTER-INVARIANT` | applicable | `no-cut` or `feed-10mm` on a model whose 62 mm geometry Prent implements and whose jobs it encodes: the option changes no raster line, in the drivers or in Prent |
| `A-COMPRESSION` | applicable | `compressed` on a model whose reference documents TIFF compression and whose 62 mm jobs Prent encodes: mode 2 is selected and the decompressed raster equals the uncompressed one, in the drivers and in Prent (issue #33, §15) |
| `C-PINS` | conflicting (before D29-OEM) | The print area matches the model's documented pin layout in neither direction |
| `C-LENGTH` | conflicting (before D29-OEM) | Die-cut printable length differs from the documented one |
| `C-PINS-XREF` | conflicting (before D29-OEM) | Page not documented for the model. Its pins contradict the layout that the other reference with the same head width documents for the media |
| `C-LENGTH-XREF` | conflicting (before D29-OEM) | As `C-PINS-XREF`, for the printable length |
| `D-NOT-IMPLEMENTED` | deferred | Documented and consistent; model, media or job encoding not implemented (after #29: functional profiles on QL-550, whose jobs the encoder rejected; none after #31) |
| `D-NO-IDENTIFIER` | deferred | Page with no compatibility identifier yet (`90X1`, `38x90`); no documented pin layout to compare with |
| `D-UNDOCUMENTED` | deferred | Page not documented for the model: its reference does not identify the media, whatever its geometry (D29-OEM, D27-NOINFER). Until #29 such a page was conflicting where it contradicted the other same-width reference (`-XREF`) |
| ~~`D-COMPRESSION`~~ | ~~deferred~~ | TIFF compression, until issue #33: Prent never compressed (P25-CMP). No observation has it since #33 (§15) |
| `A-QUALITY` | applicable | `quality` on a model whose reference defines the print-quality flag of `ESC i z` and whose 62 mm jobs Prent encodes: the raster is unchanged, in the drivers and in Prent, and Prent's job differs only in bit 6 of n1 (issue #39, §18) |
| `D-QUALITY` | deferred | Print-quality priority, until issue #39: not implemented. Kept for a model whose jobs the encoder rejects or whose reference does not define the flag; no observation has it since #39 |
| `A-MULTIPAGE` | applicable | Multi-page and copies (issue #37): Prent's job for the labels and copies the sequence implies has exactly the observed page sequence (§17) |
| `D-MULTIPAGE` | deferred | Multi-page and copies, until issue #37: Prent encoded single pages only. Kept for a model whose jobs the encoder rejects; no observation has it since #37 |
| `X-MIRROR` | excluded | Mirror printing: an image transformation, not a printer function (§8) |
| `X-COPY-EXPANSION` | excluded | A page sequence that is not D27-COPY's label-major expansion (for example a collated `ABCABC`): driver copy expansion is not reproduced. No exported observation has it (§17) |

A deferred or conflicting page that no reference documents for the model is still an
**unknown** combination (D7-Q05). [B] never makes a combination supported.

### 5.1 Totals (all 624)

After issue #29 and D29-OEM (§13). Issue #31 (§14) and issue #33 (§15) moved 3 and 21
functional observations to applicable, issue #37 (§17) the 54 multipage observations and issue
#39 (§18) the 36 quality observations: the current totals are 560 applicable, 0 conflicting, 28
deferred and 36 excluded.

| Disposition | Baseline | Functional | Multipage | Total |
|---|---|---|---|---|
| applicable | 389 | 57 | 0 | **446** |
| conflicting | 0 | 0 | 0 | **0** |
| deferred | 28 | 60 | 54 | **142** |
| excluded | 0 | 36 | 0 | **36** |
| **Total** | **417** | **153** | **54** | **624** |

Reason totals (each observation here has one reason):

| Reason | Count |
|---|---|
| `A-GEOMETRY` | 352 |
| `A-GEOMETRY-OEM` | 37 |
| `A-RASTER-INVARIANT` | 57 |
| `D-NOT-IMPLEMENTED` | 3 functional |
| `D-UNDOCUMENTED` | 10 |
| `D-NO-IDENTIFIER` | 18 |
| `D-COMPRESSION` | 21 |
| `D-QUALITY` | 36 |
| `D-MULTIPAGE` | 54 |
| `X-MIRROR` | 36 |

The 47 documentation discrepancies of §6 are unchanged and still computed (`discrepancies()`):
27 `C-PINS`, 10 `C-LENGTH`, 8 `C-PINS-XREF` and 2 `C-LENGTH-XREF`. At the end of issue #27 the
totals were 50 applicable, 47 conflicting, 491 deferred and 36 excluded; the tables in §5.2 and
§5.3 show that state, and §13 the change.

The previous review round (PR #28, first commit) counted 35 applicable, 60 conflicting, 465
deferred and 64 excluded. The changes are:

- D27-ORI turns the 24 margin-side conflicts (BR-C21) into supporting evidence:
  - 15 implemented QL-820NWB continuous observations became applicable;
  - 8 unimplemented die-cut observations became deferred;
  - QL-820NWB `29x42` stays conflicting, for its length.
- BR-Q21 turns the 28 baseline exclusions into deferred (18) or conflicting (10) observations.

### 5.2 Baseline (417)

State at the end of issue #27. Issue #29 made every `D-NOT-IMPLEMENTED` row below applicable
(§13). Counts are observations. Continuous pages carry three patterns each, die-cut pages one.

| Disposition (reason) | Models | Pages | Count |
|---|---|---|---|
| applicable (`A-GEOMETRY`) | QL-700, QL-820NWB | each: `12X1` `29X1` `38X1` `50X1` `54X1` `62X1` (×3), `62x29` | 2 × 19 = 38 |
| conflicting (`C-PINS`, BR-C22) | QL-800, QL-810W, QL-820NWB | `54x29` | 3 |
| conflicting (`C-LENGTH`, BR-C23) | QL-800, QL-810W, QL-820NWB, QL-1100, QL-1110NWB | `60x86` | 5 |
| conflicting (`C-LENGTH`, BR-C24) | QL-800, QL-810W, QL-820NWB, QL-1100, QL-1110NWB | `29x42` | 5 |
| conflicting (`C-LENGTH-XREF`, BR-C23, BR-C24) | QL-700 | `60x86`, `29x42` | 2 |
| conflicting (`C-PINS`, BR-C25) | QL-1050, QL-1060N, QL-1100, QL-1110NWB | `102X1` (×3) | 12 |
| conflicting (`C-PINS-XREF`, BR-C26) | QL-1050, QL-1060N | `103X1` (×3), `103x164` | 8 |
| conflicting (`C-PINS`, BR-C02) | QL-1100, QL-1110NWB | `62X1` (×3), `62x29`, `62x100` | 10 |
| conflicting (`C-PINS`, BR-C04) | QL-1100, QL-1110NWB | `23x23` | 2 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-550, QL-570, QL-580N, QL-650TD, QL-800, QL-810W | each: the 6 continuous pages (×3) and 11 die-cut pages `12Dia` `17x54` `17x87` `23x23` `24Dia` `29x90` `39x48` `52x29` `58Dia` `62x29` `62x100` | 6 × 29 = 174 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-1050, QL-1060N | each: the 6 continuous pages (×3) and `12Dia` `17x54` `17x87` `23x23` `24Dia` `29x90` `39x48` `52x29` `58Dia` `62x29` `62x100` `102x51` `102x152` | 2 × 31 = 62 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-1100, QL-1110NWB | each: `12X1` `29X1` `38X1` `50X1` `54X1` `103X1` (×3) and `12Dia` `17x54` `17x87` `24Dia` `29x90` `39x48` `52x29` `58Dia` `102x51` `102x152` `103x164` | 2 × 29 = 58 |
| deferred (`D-NOT-IMPLEMENTED`) | QL-700, QL-820NWB | each: `12Dia` `17x54` `17x87` `23x23` `24Dia` `29x90` `39x48` `52x29` `58Dia` `62x100` | 2 × 10 = 20 |
| deferred (`D-NO-IDENTIFIER`) | all 12 | `38x90` | 12 |
| deferred (`D-NO-IDENTIFIER`) | QL-1050, QL-1060N | `90X1` (×3) | 6 |
| **Total** | | | **417** |

### 5.3 Functional (153) and multipage (54)

State at the end of issue #27; for issue #29 see §13.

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

Of the 389 baseline observations of pages documented for their model, 362 put the print area
exactly on the documented pin layout:

- 311 put Brother's "right" margin at raster bit 0;
- 51 are on symmetric layouts;
- **none** puts Brother's "left" margin at bit 0;
- the other 27 match the documented layout in neither direction (`C-PINS`).

Ten die-cut observations differ in printable length (`C-LENGTH`). Every observed width equals
the documented printable width except on `54x29` and `102X1`. Continuous output is exactly as
long as the input (800, 832 or 1000 lines): no padding to a fixed length is observed.

Discrepancies with the documentation ([findings.md §1](findings.md#1-conflicts-and-defects-in-the-references)):

| Finding | Where | Documented [M] (left / print / right; length) | Observed [B] (bit-0 margin / width / far margin; length) |
|---|---|---|---|
| BR-C21 (**resolved**, D27-ORI) | Every documented asymmetric layout, all 12 driver sets | "left" margin at the first byte, derived for QL-820NWB (D25-ORI [D], superseded) | "right" margin at bit 0 in all 311 asymmetric observations (§7) |
| BR-C22 | `54x29`, QL-800 family | 59 / 602 / 59 | 70 / 596 / 54 |
| BR-C23 | `60x86`, QL-800 and QL-1100 families; the QL-700 driver too | length 954 | length 944. The widths agree: 24/672/24 on 720 pins, 68 at bit 0 on 1296 pins |
| BR-C24 | `29x42`, QL-800 and QL-1100 families; the QL-700 driver too | length 425 | length 426 |
| BR-C25 | `102` continuous, QL-1050/1060N and QL-1100/1110NWB | 76 / 1164 / 56 | 74 / 1146 / 76: 18 dots narrower, on the bit-0 side |
| BR-C26 | `103X1`, `103x164` from the QL-1050/1060N drivers (V6 lists no 103 mm media) | 58 / 1200 / 38 (QL1100, the other 1296-pin reference) | 56 / 1164 / 76: the 102 mm layout. `103x164` length 1822 agrees |
| BR-C02 (open) | `62`, `62x29`, `62x100`, QL-1100 family | 544 / 696 / 44 (`62`) and 554 / 696 / 56 (die-cut): neither sums to 1296 | 56 / 696 / 544, the V6-1296 layout, in captures byte-identical to the QL-1050 driver's (V-6) |
| BR-C04 (open) | `23x23`, QL-1100 family | 975 / 236 / 85 | 84 / 236 / 976, the V6-1296 layout, in captures byte-identical to the QL-1050 driver's |

*State at the end of issue #27:* no value was changed to match the drivers; BR-C02 and BR-C04
stayed unresolved (BR-Q20). *Issue #29, D29-OEM:* BR-C02, BR-C04 and BR-C22 to BR-C25 are
resolved for raster geometry from these observations; the documented values in this table
stay on record. BR-C26 stays unknown, because V6 does not identify 103 mm media. Driver
geometry is not taken as evidence of a physical hardware limit
([models-and-media.md §9.4](model-and-media-investigation.md#94-raster-geometry-from-the-driver-output)).

Deferred pages without documented pins: `90X1` has 125 / 1026 / 145, and `38x90` has the `38`
continuous layout with length 991. A Prent identifier and a documented layout are needed
before either is implemented (BR-Q02).

## 7. Orientation (issue #25 reassessed; decision D27-ORI)

| Component (BR-HW01) | QL-820NWB: Prent hardware [H] | All 12 driver sets [B] |
|---|---|---|
| Feed order (O1) | Raster line 0 first [H] | Not observable |
| Column 0 end (`y`) | `L`: last-byte end [H] | `L` (A2) |
| Bit order (`z`) | `M`: MSB first [H] | `M` (A1; `L` would break the contiguous ranges at non-byte boundaries) |
| Margin at the first byte (`x`) | Not printed: on 62 mm both margins are 12 pins | **`R`** on all 311 asymmetric observations |

The drivers agree with everything QL-820NWB has printed. In the first review round they
contradicted only the margin letter `L`, and that letter had been derived from the roll
mechanics (D25-MECH), not printed (BR-C21). On 29 mm tape, for example, the drivers fill
positions 6 to 311 of 720, while `H-LLM` would fill 408 to 713.

**Decision D27-ORI (maintainer, 2026-12-06; resolves BR-Q19 and BR-C21):**

- **`H-RLM` is the implementation rule** for Brother QL raster lines. It puts Brother's
  "right" margin at the first data byte, logical column 0 at the last-byte end of the print
  area, and the MSB first. It is a resolved rule, not a provisional hypothesis.
- **The OEM driver's raster output is the reference.** Prent must produce raster data
  equivalent to the OEM driver's for equivalent inputs. The physical orientation and internal
  addressing of the print head do not matter for this decision.
- **The 311 consistent asymmetric observations** from all 12 driver sets are sufficient
  evidence [B] to resolve it. 24 are from QL-820NWB (15 on implemented media) and 23 from
  QL-700 (15 on implemented media). The 51 symmetric observations agree as well.
- **The mechanical deduction that supported margin letter `L` is superseded** (D25-ORI's
  margin letter and the D25-MECH consequence). The registration and exit observations of
  D25-MECH stay on record as observations.
- **The 62 mm prints [H] on QL-820NWB still count.** On every symmetric layout `H-LLM` and
  `H-RLM` give identical bytes, so those labels are consistent with the rule.
- **Physical testing is ordinary integration testing,** for example `BR-HW01-ALN-1` on 29 mm,
  QL-700 prints and #25. It is not an approval gate for this decision. A physical result that
  disagrees with the OEM output would be recorded as a new finding.
- **Scope.** The rule covers the models whose OEM driver output was observed (the 12 in §1).
  For models outside the dataset (QL-500, QL-560, QL-600, QL-710W, QL-720NW, QL-1115NWB) it is
  not established.
- **No runtime change in #27.** No runtime code is changed, so the encoder still takes an
  explicit `RasterOrientation`. The driver that follows applies `H-RLM`.

**Raster bits and head pins (D27-BITPOS).** A [B] position is a raster position. Which physical
pin it drives, and which tape edge that is, is [H] or [D] only. The review keeps those layers
apart: the tests compare positions in the raster data; physical sides appear only in [H]
records.

## 8. Functional profiles and multi-page cases

### 8.1 Functional (62 mm continuous)

| Profile | Observed [B] | Prent | Disposition |
|---|---|---|---|
| `no-cut` | Raster unchanged, compression 0, all 12 | `NO_CUT` changes only `ESC i M`/`A`/`K` | applicable on QL-700, QL-820NWB; deferred on 10 |
| `feed-10mm` | Raster unchanged, 8 driver sets (not QL-550/570/580N/650TD) | `margin_dots` changes only `ESC i d`; tested with 118 dots, an independent conversion of 10 mm (A5) | applicable on QL-700, QL-820NWB; deferred on 6 |
| `compressed` | Mode 2; decompressed raster unchanged; 7 driver sets | `CompressionMode.PREFERRED`/`REQUIRED`: `M 02`, PackBits lines and `Z`, decoding to the uncompressed raster (issue #33) | applicable on all 7 (§15) |
| `quality` | Raster unchanged, all 12 | `PrintPriority.QUALITY`: bit 6 of `ESC i z` n1 only, `86h` becoming `C6h` (issue #39) | applicable on all 12 (§18) |
| `mirror` | Raster mirrored relative to the baseline, all 12 | Not offered: an image transformation the caller can apply to the image (AGENTS.md §12) | excluded |

The drivers offer `compressed` exactly on the models whose reference documents TIFF compression
on every interface ([raster-protocol.md §4.3](../../reference/brother-ql/raster-protocol.md#43-compression-support-per-model-q-07)).
They do not offer it on QL-570 (BR-C13) or QL-650TD (serial only). A missing driver option is
not evidence about the hardware (D27-NOINFER), so BR-C13 stays open.

### 8.2 Multi-page

| Case | Sequence | Driver sets | Count |
|---|---|---|---|
| `M01` | `AAA` | QL-550, QL-570, QL-580N, QL-650TD | 4 |
| `M02` | `ABC` | all 12 | 12 |
| `M03` | `ABC` | all except QL-550, QL-650TD | 10 |
| `M04` | `ABC` | all except QL-550 | 11 |
| `M05` | `ABC` | all 12 | 12 |
| `M06` | `AABBCC` | QL-700, QL-1050, QL-1060N, QL-1100, QL-1110NWB | 5 |

Until issue #37 all 54 were deferred: Prent encoded single pages only. What each case submits
is not exported (V-4), and a case that is missing for a driver set may be one of the 27
characterized deviations, which are not exported either. Since issue #37 all 54 are applicable
(§17): every exported sequence is D27-COPY's label-major order, which Prent encodes.

## 9. Design decisions given with issue #27

Given by the maintainer with the issue #27 assignment, 2026-12-06, for the Brother QL work that
follows. Recorded in [findings.md §0](findings.md#0-maintainer-decisions-2026-12-05) together
with D27-ORI (§7).

| Ref | Decision |
|---|---|
| D27-COPY | Copies are explicit raster repetition. Each unique image is rasterized once and its raster data reused for later copies. Inconsistent Brother/CUPS copy expansion is not reproduced |
| D27-NOFEED | Destructive legacy feed behaviour is not reproduced |
| D27-NOPAD | Unnecessary fixed-length legacy padding is not reproduced |
| D27-NOPAGE | CUPS page-size restrictions are not inherited |
| D27-NOREDUNDANT | Redundant commands are not sent just for byte-for-byte equivalence with a driver |
| D27-BITPOS | Observed raster bit positions are kept distinct from physical print-head positions |
| D27-NOINFER | A hardware capability is not inferred, either way, from options a CUPS driver lacks |

## 10. Maintainer decisions and open questions

Decided 2026-12-06:

| Ref | Decision |
|---|---|
| BR-Q18 | **Approved.** The laboratory decoder's bit numbering is verified (A1, §3): bit 0 is the MSB of the first raster byte. Horizontal mirroring reverses image columns, not the raster row order (A2) |
| BR-Q19 | **Resolved: D27-ORI (§7).** `H-RLM` is the implementation rule; the OEM raster output is the reference; the 311 asymmetric observations [B] are sufficient; the mechanical deduction for `L` is superseded; the 62 mm prints [H] are consistent with the rule; physical prints are ordinary integration tests, not an approval gate |
| BR-Q20 | **Approved.** BR-C02 and BR-C04 stay unresolved: identical QL-1050 and QL-1100 driver output does not establish independent hardware geometry |
| BR-Q21 | **Approved.** The [B] evidence class, the provenance record and the disposition method. [M] and [D] keep their meanings. A page is no longer excluded solely for lacking an identifier or for missing from the model's reference (§5) |

Still open:

| Ref | Question |
|---|---|
| PV-05 | Licence review of the 12 observed Brother driver packages ([provenance.md](../../provenance.md#open-questions)). Licence compliance is **not** established |
| Integration tests on hardware | `BR-HW01-ALN-1` on 29 mm, QL-700 prints and the rest of #25: ordinary integration testing of the implementation, not open decisions |
| BR-C26 | 103 mm media on QL-1050/1060N: V6 does not identify them. BR-C22 to BR-C25, BR-C02 and BR-C04 were resolved by D29-OEM (§13) |
| `review_required` | Stays `true`. Removing it needs the maintainer's explicit approval |

## 11. Regression tests

`tests/protocol/test_brother_ql_blackbox.py`, with the rules in
`tests/support/brother_ql_blackbox.py`. No test needs CUPS, a driver, a capture or a printer.

| Test | Covers |
|---|---|
| `test_fixture_is_the_reviewed_file`, `test_review_requirement_is_kept` | The reviewed file (SHA-256) and its `review_required` flag |
| Structure, uniqueness, completeness, consistency tests (§4) | All 624 observations; the loader's negative cases |
| `test_every_observation_has_one_disposition`, `test_reason_totals`, `test_discrepancies_are_the_reviewed_ones` | §5 totals and the full list of documentation discrepancies, and their D29-OEM dispositions; every observation is accounted for |
| `test_bit_numbering_is_the_laboratory_decoders` (3 cases) | The laboratory's Pillow verification of A1, and that the tests count bit positions the same way |
| `test_no_driver_puts_the_left_margin_at_bit_zero` | The 311 / 51 / 27 placement split across all 389 documented baseline observations, against the documented pin tables |
| `test_documented_tables_match_the_prent_catalogue` | The review's documented values are those of Prent's catalogue for the 208 combinations with documented geometry; the other 25 differ from the documentation (D29-OEM) |
| `test_prent_reproduces_observed_geometry` (389 cases) | Every applicable baseline observation. Prent prepares and packs a probe image that the test generates itself, under all eight hypotheses. Exactly the expected ones reproduce the first bit, last bit, height and column-0 position: `H-RLM` alone on asymmetric layouts, `H-LLM` and `H-RLM` on symmetric ones |
| `test_production_encoder_reproduces_observed_geometry` (389 cases) | The same, through `encode_prepared_image`, under each consistent hypothesis and under the default, the model's catalogued rule: continuous media on all 12 models (234, since #31), die-cut and round media on all 12 models (155, since #35) |
| `test_encoder_cases_are_the_reviewed_ones`, `test_die_cut_encoder_rejects_exactly_the_unresolved_margins` | The 234 + 155 split, and that no model is left out of die-cut encoding (`DIE_CUT_ENCODER_REJECTS` is empty, as no catalogued die-cut margin is `Unresolved`, D35-FEED) |
| `test_implementation_rule_reproduces_the_drivers` (389 cases) | D27-ORI on all 12 models: the rule `H-RLM` reproduces every implemented layout; `H-LLM` only the symmetric ones |
| `test_catalogued_orientation_reproduces_the_drivers` (389 cases) | Each model's catalogued `raster_orientation` is `H-RLM` and reproduces its driver's output |
| `test_option_changes_control_codes_only` (60 cases) | `no-cut` and `feed-10mm`: Prent's cutter and margin settings change bytes, never a raster line, under all eight hypotheses |
| `test_quality_cases_are_the_reviewed_ones`, `test_prent_offers_quality_exactly_where_the_reference_defines_it`, `test_quality_priority_preserves_the_raster` (36 cases) | Since #39: the 36 quality observations of all 12 models; quality priority sets only bit 6 of `ESC i z` n1 (`86h` to `C6h`) and leaves every raster line, the line count and `ESC i K` unchanged, under all eight hypotheses and, where documented, compressed (§18) |
| `test_copy_expansion_rule` (8), `test_multipage_cases_are_the_reviewed_ones`, `test_prent_reproduces_the_observed_page_sequence` (54 cases) | Since #37: the review rule for page sequences; the 54 multipage observations of all 12 models; Prent's job for the implied labels and copies has the observed page sequence (§17) |
| `test_catalogue_implements_exactly_the_dataset_models`, `test_supported_exactly_where_the_review_finds_it_implemented` (12), `test_driver_geometry_is_used_only_where_the_documentation_differs`, `test_pages_the_reference_does_not_identify_stay_unknown` (6), `test_every_supported_combination_is_observed` (12) | The catalogue and the review agree (§13): supported exactly when the model's reference identifies the media; driver geometry used exactly for the documented media that differ; pages the reference does not identify stay unknown; every supported combination covered by the model's own driver output |

The tests encode Prent's own input images; they never compare a fixture value with itself.
Deferred and excluded observations are only accounted for.

## 12. Coverage

Model coverage after issue #29. "Supported" means that Prent's catalogue accepts the
combination; the encoder encodes continuous jobs for it (#19, #23, #29). None of it is a
hardware support claim (D19-IDS).

| Model | Reference [M] | Documented media | [B] pages observed | Supported in Prent | Hardware [H] |
|---|---|---|---|---|---|
| QL-550, QL-570, QL-580N, QL-650TD | V6 | 17 | 18 each (17 documented + `38x90`) | 17 media each | None |
| QL-700 | V6 | 17 | 20 (17 + `38x90`, `29x42`, `60x86`) | 17 media | None |
| QL-1050, QL-1060N | V6 | 20 | 24 each (20 + `38x90`, `90X1`, `103X1`, `103x164`) | 20 media each | None |
| QL-800, QL-810W | QL800 | 20 | 21 each (20 + `38x90`) | 20 media each | None |
| QL-820NWB | QL800 | 20 | 21 (20 + `38x90`) | 20 media | 62 mm continuous orientation (#25) |
| QL-1100, QL-1110NWB | QL1100 | 24 | 25 each (24 + `38x90`) | 24 media each | None |
| QL-500, QL-560, QL-600, QL-710W, QL-720NW, QL-1115NWB | as documented | as documented | Not in the dataset | No | None |
| QL-1100NWB | none | none | Not in the dataset | No | None |

Every supported combination has applicable [B] observations from the model's own driver. Die-cut
and round media are prepared, packed and, since issue #35, encoded on all 12 models (§16).

Not in the dataset: `18`, `39x90`, `62red` and the two-colour profile (no driver page), and
600 dpi output.

## 13. Catalogue expansion (issue #29)

*2026-12-06.* Issue #29 implemented the geometry of every model in the dataset
([models-and-media.md §9](model-and-media-investigation.md#9-catalogue-issue-29)), with the maintainer's
decisions D29-Q02 (name correspondence approved) and D29-OEM (consistent model-specific driver
output takes precedence over conflicting documentation for raster geometry; media
identification stays with the documentation). The dataset is unchanged and keeps
`review_required: true`. The review rules in `tests/support/brother_ql_blackbox.py` take
Prent's scope as the 12 models, the 25 documented media, the media whose raster geometry
follows the drivers per family (`OBSERVED_GEOMETRY`) and the models whose jobs the encoder
rejects (`ENCODER_REJECTS`: QL-550). A test checks each of these sets against the catalogue.

Newly applicable observations (396):

| From | To | Models | Count |
|---|---|---|---|
| `D-NOT-IMPLEMENTED` (baseline) | `A-GEOMETRY` | QL-550, QL-570, QL-580N, QL-650TD, QL-800, QL-810W | 6 × 29 = 174 |
| `D-NOT-IMPLEMENTED` (baseline) | `A-GEOMETRY` | QL-1050, QL-1060N | 2 × 31 = 62 |
| `D-NOT-IMPLEMENTED` (baseline) | `A-GEOMETRY` | QL-1100, QL-1110NWB | 2 × 29 = 58 |
| `D-NOT-IMPLEMENTED` (baseline) | `A-GEOMETRY` | QL-700, QL-820NWB: the 10 die-cut and round pages | 2 × 10 = 20 |
| `C-PINS` (BR-C22, BR-C25, BR-C02, BR-C04) | `A-GEOMETRY-OEM` | QL-800 family `54x29`; QL-1050, QL-1060N, QL-1100, QL-1110NWB `102X1`; QL-1100 family `62X1`, `62x29`, `62x100`, `23x23` | 3 + 12 + 12 = 27 |
| `C-LENGTH` (BR-C23, BR-C24) | `A-GEOMETRY-OEM` | QL-800 and QL-1100 families `60x86`, `29x42` | 10 |
| `D-NOT-IMPLEMENTED` (functional) | `A-RASTER-INVARIANT` | `no-cut` on QL-570, QL-580N, QL-650TD, QL-800, QL-810W, QL-1050, QL-1060N, QL-1100, QL-1110NWB | 9 × 3 = 27 |
| `D-NOT-IMPLEMENTED` (functional) | `A-RASTER-INVARIANT` | `feed-10mm` on QL-800, QL-810W, QL-1050, QL-1060N, QL-1100, QL-1110NWB | 6 × 3 = 18 |

The 10 cross-reference conflicts (`C-PINS-XREF`: QL-1050/1060N `103X1`, `103x164`, BR-C26;
`C-LENGTH-XREF`: QL-700 `29x42`, `60x86`) became `D-UNDOCUMENTED`: the model's reference does not
identify those media, so they stay unknown in the catalogue. Still deferred among the
functional profiles: `no-cut` on QL-550, whose jobs the encoder rejects (3). The functional
tests use the model's documented cutting: auto cut every label, or cut at end only on QL-650TD
(no `ESC i A`).

Every one of the 389 applicable baseline observations is reproduced under `H-RLM`, the rule each
catalogued model carries, and under no other hypothesis on asymmetric layouts. The documented
values behind the 47 discrepancies stay on record (§6, models-and-media.md §6 and §9.4) and are
still checked by `test_discrepancies_are_the_reviewed_ones`. No value is carried over from
another model's driver: the V-6 byte-identical driver sets support only their own models'
combinations. The driver geometry is evidence about driver output, not of a physical hardware
limit.

## 14. Model-specific command generation (issue #31)

*2026-12-07.* The encoder frames continuous single-page jobs for all 12 models (architecture
decision 52). The dataset is unchanged and keeps `review_required: true`; `ENCODER_REJECTS` is
now empty.

Newly applicable observations (3):

| From | To | Model | Profile | Count |
|---|---|---|---|---|
| `D-NOT-IMPLEMENTED` (functional) | `A-RASTER-INVARIANT` | QL-550 | `no-cut` (×3) | 3 |

Totals: 449 applicable, 0 conflicting, 139 deferred, 36 excluded. The end-to-end encoder test
now covers the 18 QL-550 continuous baseline observations too (234 cases, up from 216), and
also encodes each one with the default orientation, the model's catalogued `H-RLM`.

The functional tests now use one cutter setting, `CUT_EACH_LABEL`, on every model: the encoder
leaves out `ESC i A` on QL-550 and QL-650TD and `ESC i K` on QL-550. The observations record
only the raster, so they confirm that the cutter and margin settings leave every raster line
unchanged; they say nothing about the control codes the drivers send, and Prent does not copy
them (D27-NOREDUNDANT). `feed-10mm` is not observed on QL-550/570/580N/650TD; Prent sends
`ESC i d` there as V6 documents it, and a missing driver option is not evidence either way
(D27-NOINFER). The `compressed`, `quality` and multi-page observations stay deferred.

## 15. PackBits compression (issue #33)

*2026-12-07.* The encoder compresses where the model's reference documents TIFF compression
(architecture decision 53). The dataset is unchanged and keeps `review_required: true`.

Newly applicable observations (21):

| From | To | Models | Profile | Count |
|---|---|---|---|---|
| `D-COMPRESSION` | `A-COMPRESSION` | QL-580N, QL-810W, QL-820NWB, QL-1050, QL-1060N, QL-1100, QL-1110NWB | `compressed` (×3) | 21 |

Totals: 470 applicable, 0 conflicting, 118 deferred, 36 excluded.

The observations record the compression mode (2) and that the decompressed raster equals the
baseline; they hold no compressed bytes, and Prent's need not match the drivers' (issue #33).
`test_compression_preserves_the_raster` encodes an independent 62 mm input with blank, black,
noisy and asymmetric lines under `PREFERRED` and `REQUIRED` on each model, checks that only
`M 00` becomes `M 02` in the control codes, and decodes the raster with an independent PackBits
decoder (`tests/support/packbits_decoder.py`) to exactly the uncompressed lines. The set of
models Prent compresses on is the documented one (`COMPRESSION_DOCUMENTED`), which is also the
set of driver sets that offer the option; neither is inferred from the other (D27-NOINFER):
QL-570 (BR-C13) and QL-650TD (serial only) stay `UNKNOWN` and are never compressed.

## 16. Die-cut and round label encoding (issue #35)

*2026-12-07.* The encoder frames die-cut and round labels as fixed-length pages (architecture
decision 54). The dataset is unchanged and keeps `review_required: true`.

No disposition changes: totals stay 470 applicable, 0 conflicting, 118 deferred, 36 excluded.
The die-cut and round baseline observations were already applicable for geometry (`A-GEOMETRY`
and `A-GEOMETRY-OEM`, issue #29); none of the 118 deferred observations concerns die-cut
encoding (`D-UNDOCUMENTED` 10, `D-NO-IDENTIFIER` 18, `D-QUALITY` 36, `D-MULTIPAGE` 54).

What changes is the depth of the check. `test_production_encoder_reproduces_observed_geometry`
now runs all 155 die-cut and round observations through the production encoder, as it did the
continuous ones: Prent encodes an independent probe image of the label's printable size into a
complete job and reproduces the observed first and last active bit, height and column-0
position under `H-RLM`. The height equals the `ESC i z` line count: the job holds exactly the
printable length, with no padding.

| Models | Die-cut and round pages | Observations |
|---|---|---|
| QL-550, QL-570, QL-580N, QL-650TD, QL-700 | 11 each | 55 |
| QL-1050, QL-1060N | 13 each | 26 |
| QL-800, QL-810W, QL-820NWB | 14 each | 42 |
| QL-1100, QL-1110NWB | 16 each | 32 |

**Control-code evidence (D35-FEED, D35-LEN).** The reviewed fixture records raster geometry only;
it holds no `ESC i z`, `ESC i d` or cutter bytes. For issue #35 the laboratory inspected the
existing captures behind it for two control codes, and the maintainer reported the results on
PR #36:

| Command | Models | Media | Observed [B] | Count |
|---|---|---|---|---|
| `ESC i d` | QL-550, QL-570, QL-580N | fixed-length pages | 0 | 12 each |
| `ESC i d` | QL-700 | fixed-length pages | 0 | 14 |
| `ESC i z` | QL-1050, QL-1060N | `102x152` | width 102, length 152 | — |
| `ESC i z` | QL-1100, QL-1110NWB | `60x86` | width 60, length 86 | — |
| `ESC i z` | QL-1050, QL-1060N, QL-1100, QL-1110NWB | `103X1` | width 104, length 0 | 4 |
| `ESC i z` | QL-1050, QL-1060N, QL-1100, QL-1110NWB | `103x164` | width 104, length 164 | 4 |

These observations are not in `observations.json`, which is unchanged (its SHA-256 is still
checked), and are not regression-tested against a fixture. Prent's values are typed in
`tests/unit/test_brother_ql_raster_die_cut.py` and `test_brother_ql_raster_job.py`. The eight
103 mm captures confirm the width 104 of QL1100's `ESC i z` example [M] (D35-W104). The
QL-1050/1060N captures confirm the protocol value only: V6 does not identify 103 mm media, so
those combinations stay unknown (BR-C26, unchanged).
The other die-cut control codes (P35-DIE) come from the references.

## 17. Multi-page jobs and copies (issue #37)

*2026-12-07.* The encoder encodes several labels and copies as one multi-page job (architecture
decision 55, P37-PAGE). The dataset is unchanged and keeps `review_required: true`.

Newly applicable observations (54):

| From | To | Cases | Sequence | Models | Count |
|---|---|---|---|---|---|
| `D-MULTIPAGE` | `A-MULTIPAGE` | `M02`, `M03`, `M04`, `M05` | `ABC` | per §8.2 | 45 |
| `D-MULTIPAGE` | `A-MULTIPAGE` | `M01` | `AAA` | QL-550, QL-570, QL-580N, QL-650TD | 4 |
| `D-MULTIPAGE` | `A-MULTIPAGE` | `M06` | `AABBCC` | QL-700, QL-1050, QL-1060N, QL-1100, QL-1110NWB | 5 |

Totals: 524 applicable, 0 conflicting, 64 deferred, 36 excluded. The remaining deferred
observations are `D-UNDOCUMENTED` 10, `D-NO-IDENTIFIER` 18 and `D-QUALITY` 36.

**What is checked.** The observations record the page sequence only: not the input, page count
or copy count (V-4), and not the media. The review reads a sequence as labels and copies (A4):
the distinct letters are the labels and the length of their equal runs the copies, so `ABC` is
three labels with one copy, `AAA` one label with three copies and `AABBCC` three labels with two
copies (`copy_expansion()`). A sequence that is not such an expansion would be excluded
(`X-COPY-EXPANSION`, D27-COPY); none is. `test_prent_reproduces_the_observed_page_sequence`
prepares independent, distinct label images, encodes them with `encode_prepared_images` and
the implied copies on 62 mm continuous and `62x29` die-cut media, uncompressed and, on the seven
models that document it, compressed, splits the job with an independent parser
(`tests/support/brother_ql_job_parser.py`) and identifies each page by its label's single-page
raster. The page sequence must equal the observed one, with n9 0 on the first page and 1 on the
others, `0C` between pages, `1A` at the end and each page's line count equal to its lines.

**What is not checked.** The fixture holds no control codes, so Prent's per-page commands are
not compared with the drivers'; they follow the references (raster-protocol.md §1, §8, §9).
The maintainer reported with the issue #37 assignment that the laboratory's multi-page captures
end intermediate pages with `0C` and the last with `1A`, with n9 0 on the first page and 1 on
later ones [B], which is the framing Prent sends; that report is not in the fixture and not
tested against it. Of the 69 multi-page and copy captures, the 15 not exported as conformant
observations are not used. Copy order follows D27-COPY, which happens to match every exported driver
sequence; a driver's copy expansion is never the reason for Prent's.

## 18. Speed and quality priority (issue #39)

*2026-12-07.* The encoder sends speed or quality priority (architecture decision 56,
P39-QUAL). The dataset is unchanged and keeps `review_required: true`.

Newly applicable observations (36):

| From | To | Profile | Models | Count |
|---|---|---|---|---|
| `D-QUALITY` | `A-QUALITY` | `quality` (×3 patterns) | all 12 | 36 |

Totals: 560 applicable, 0 conflicting, 28 deferred, 36 excluded. The remaining deferred
observations are `D-UNDOCUMENTED` 10 and `D-NO-IDENTIFIER` 18.

**What is checked.** The observations record that each driver set's `quality` profile leaves
the raster unchanged and uncompressed on 62 mm continuous tape. `test_quality_priority_preserves_the_raster`
prepares an independent 62 mm label, encodes it with speed and with quality priority under all
eight orientation hypotheses, uncompressed and, on the seven models that document TIFF,
compressed, splits both jobs with the independent parser and checks that n1 of `ESC i z` is
`86h` for speed and `C6h` for quality (type, width and printer recovery, plus `40h`); that the
jobs differ in that byte only; that the raster lines and the line count are identical; and that
`ESC i K` keeps high resolution off. Quality priority is offered on exactly the models whose
reference defines the flag: all 12 (`QUALITY_DOCUMENTED`).

**What is not checked against the fixture.** The fixture holds no control codes. The maintainer
reported with the issue #39 assignment that the laboratory's 36 quality captures, on the tested
continuous media, send n1 `86h` for speed priority and `C6h` for quality priority, with
unchanged raster content and 300 × 300 dpi [B]; Prent sends the same values for 62 mm
continuous tape with printer recovery. That report is not in the fixture. The complete flag
values are not generalised: on die-cut and round media Prent adds `40h` to the media type,
width and length flags (`0Eh`, `8Eh` with recovery), which no exported observation covers.
What quality priority changes physically (speed, darkness) is not documented [U] and not
verified on hardware.
