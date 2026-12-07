# Brother QL models and media: applicability and geometry

> **Archived historical record.** This snapshot preserves the development record.
> See the [documentation index](../../README.md) for current behavior.

Approved 2026-12-05 (decisions in [findings.md §0](findings.md#0-maintainer-decisions-2026-12-05)). The evidence tags ([M] [D] [H] [T] [U]) and the citation form are
defined in [README.md](protocol-research-index.md#evidence-classes). No value here has been verified on
hardware.

Serves: TC-ID-04, TC-ID-07, TC-MD-01 to TC-MD-07, TC-IM-03, TC-IM-05, TC-IM-13; Q-02, Q-03,
Q-12, Q-13, Q-14.

**Implementation (issues #19 and #29).** Issue #19 implemented QL-700 (V6-720) and QL-820NWB
(R101-720) with the media `12`, `29`, `38`, `50`, `54`, `62` and `62x29`, under decisions
D19-SCOPE to D19-GEO ([findings.md §0](findings.md#0-maintainer-decisions-2026-12-05)). Issue #29
extended the catalogue to the 12 models of the black-box reference dataset and to 25 media,
with 233 supported model/media combinations (§9). The §3 dispositions of all 28 media
identifiers are implemented for every catalogued model. QL-500, QL-560, QL-600, QL-710W,
QL-720NW, QL-1115NWB and QL-1100NWB, and the media `18`, `39x90` and `62red`, are
documentation only. The catalogue feeds image preparation and the
raster encoder (#21 to #39) and the `brother_ql_raster` driver (#41), which accepts exactly the
233 supported combinations; only the 62 mm QL-820NWB orientation labels have been printed on
hardware (D25-ORI).

## 1. Reference families

The four primary references group the 19 model identifiers into five *head families*. A family
shares one print head width and one geometry table. Common protocol facts are described once in
[raster-protocol.md](../../reference/brother-ql/raster-protocol.md), and per-model differences are listed in §2.

| Family | Reference | Head pins | Raster line bytes (uncompressed) | Models |
|---|---|---|---|---|
| **V6-720** | V6 | 720 [M] (V6 §3.2.5 p.11) | 90 [M] (V6 §5 `g` p.24) | QL-500, QL-550, QL-560, QL-570, QL-580N, QL-650TD, QL-700 |
| **V6-1296** | V6 | 1296 [M] (V6 §3.2.5 p.12) | 162 [M] (V6 §5 `g` p.24) | QL-1050, QL-1060N |
| **R102-720** | QL600 | 720 [M] (QL600 §2.3.5 p.23) | 90 by the pin table [M] (p.24) and the compression text [M] (p.37). **104** by the `g` command text [M] (p.33). Conflict BR-C01 [U] | QL-600, QL-710W, QL-720NW |
| **R101-720** | QL800 | 720 [M] (QL800 §2.3.5 p.23) | 90 [M] (QL800 `g` p.34) | QL-800, QL-810W, QL-820NWB |
| **R100-1296** | QL1100 | 1296 [M] (QL1100 §2.3.5 p.23) | 162 [M] (QL1100 `g` p.35) | QL-1100, QL-1110NWB, QL-1115NWB |

Raster line bytes × 8 = head pins in every family (90 × 8 = 720, 162 × 8 = 1296) [D]. This
also shows that the value 104 in QL600 p.33 does not match the 720-pin head (BR-C01).

## 2. Model-to-reference applicability matrix (19 identifiers)

"Named" means the identifier appears, with this exact spelling, in the model list on the
reference's cover and in its USB product-ID table and status model-code table. *Min/max* are
for continuous-length tape at 300 dpi along the feed. Die-cut lengths are fixed by the label
(§6).

| Identifier | Reference | Family | Resolution [M] | Min / max continuous length, dots [M] | Interfaces documented [M] | Status of the identifier |
|---|---|---|---|---|---|---|
| `QL-500` | V6 | V6-720 | 300 × 300 only | 295 / 11811 | USB (USB sequential only) | Named |
| `QL-550` | V6 | V6-720 | 300 × 300 only | 295 / 11811 | USB (USB sequential only) | Named |
| `QL-560` | V6 | V6-720 | 300 × 300 only | 295 / 11811 | USB (USB sequential only) | Named |
| `QL-570` | V6 | V6-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB (USB sequential only) | Named |
| `QL-580N` | V6 | V6-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB, serial, network | Named |
| `QL-650TD` | V6 | V6-720 | 300 × 300 only | 295 / 11811 | USB, serial | Named |
| `QL-700` | V6 | V6-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB (printer class, or mass-storage class selected by a button) | Named |
| `QL-1050` | V6 | V6-1296 | 300 × 300 only | 295 / 35433 | USB, serial | Named |
| `QL-1060N` | V6 | V6-1296 | 300 × 300 only | 295 / 35433 | USB, serial, network | Named |
| `QL-600` | QL600 | R102-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB (the serial and network flows are marked "QL-710W / QL-720NW Only") | Named (added in revision 1.02) |
| `QL-710W` | QL600 | R102-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB, serial, network | Named |
| `QL-720NW` | QL600 | R102-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB, serial, network | Named |
| `QL-800` | QL800 | R101-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB; network per model not stated [U] | Named |
| `QL-810W` | QL800 | R101-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB; network per model not stated [U] | Named |
| `QL-820NWB` | QL800 | R101-720 | 300 × 300; 600 along the feed | 150 / 11811 | USB; network per model not stated [U] | Named |
| `QL-1100` | QL1100 | R100-1296 | 300 × 300 (600 conflicting, BR-C06) | 301 / 35434 | USB; network per model not stated [U] | Named |
| `QL-1100NWB` | **none** | — | — | — | — | **Undocumented** [U]. See §2.2 |
| `QL-1110NWB` | QL1100 | R100-1296 | as QL-1100 | 301 / 35434 | USB; network per model not stated [U] | Named |
| `QL-1115NWB` | QL1100 | R100-1296 | as QL-1100 | 301 / 35434 | USB; network per model not stated [U] | Named; 103 mm media excluded (§3) |

Sources:

- Resolution: V6 §3.2.1 p.6 and `ESC i K` bit 6 limited to QL-570/580N/700 (p.21); QL600
  §2.3.1 p.17 and p.38; QL800 §2.3.1 p.17 and p.39; QL1100 §2.3.1 p.17 lists 300 × 300 only,
  yet its `ESC i K` p.40 defines the 600 dpi bit (BR-C06).
- Lengths: V6 §3.2.4 p.10; QL600 §2.3.4 p.21; QL800 §2.3.4 p.20–21; QL1100 §2.3.4 p.21.
- Interfaces: V6 §2 p.4 (serial: QL-580N/650TD/1050/1060N; network: QL-580N/1060N) and the
  print-method matrix in §6 p.25. QL-700 printer/mass-storage switching: V6 §2 p.4 and §7 p.35.
  QL600 flow-chart headings p.43–47. QL800 and QL1100 describe serial and network flows without
  naming which models have those interfaces (QL800 §5.5–5.9 p.44–48; QL1100 §5.5–5.9
  p.45–49). The model names (W, N, B suffixes) suggest the interfaces but are not evidence, so
  they are not used.

### 2.0 Cross-check with the QL-820NWB specification page

`BRO-WEB-QL820NWB-SPEC` (supplementary, 2026-12-05) agrees with the QL800 reference: 300 dpi head
with 720 dots, 300 × 300 dpi standard, 300 × 600 dpi high-resolution mode, an automatic cutter,
and USB, wired LAN, Wi-Fi and Bluetooth interfaces. It gives a maximum print width of 58 mm. That
is a rounded product figure: the reference's 696 dots is 58.9 mm [D]. It lists USB as "2.0 Full
Speed", while the raster reference's appendix says USB 1.1 at full speed. The bus speed is the
same, so this does not affect Prent [D]. The page lists no network ports and no minimum or
maximum length.

### 2.1 Distinguishing models at run time

Status byte 3 (series) and byte 4 (model) identify each documented model, with one exception
(see [status-and-transports.md §1.1](../../reference/brother-ql/status-and-transports.md#11-identification-bytes)).
`QL-500` and `QL-550` report the same codes [M] (V6 §4.1 p.13), so the status packet cannot
tell them apart [D]. USB product IDs do differ ([status-and-transports.md §3.1](../../reference/brother-ql/status-and-transports.md#31-identifiers)).

### 2.2 `QL-1100NWB`

Investigated on 2026-12-05:

- `BRO-QL1100-R100` names QL-1100, QL-1110NWB and QL-1115NWB on its cover (p.1). It gives USB
  product IDs (QL1100 App. A p.50) and status model codes (p.27) for exactly those three. It
  has no entry for "QL-1100NWB" [M].
- The official support manuals page for the QL-1110NWB (README) is labelled
  "QL-1110NWB/ 1110NWBc" and does not contain "QL-1100NWB".
- A web search restricted to Brother domains found no product or support page for
  "QL-1100NWB". The only Brother-hosted traces were a Brother EU brochure whose file name
  contains `ql-1100nwb`, and a comparison table whose extracted text could not be read
  reliably. Neither identifies a distinct device, and neither is a technical reference.

**Conclusion [U]:** the evidence available does not establish whether `QL-1100NWB` is a distinct
physical model, a regional or marketing name, an alias of QL-1110NWB, or a naming error in
the identifier source. Under AGENTS.md §9 and TC-ID-07 its disposition is **unknown**. It must
not be mapped to QL-1110NWB or QL-1100 specifications without further evidence, for example a
Brother document naming it, or a USB product ID and status model code read from a physical
unit [H]. Tracked as BR-Q01.

## 3. Media-to-reference applicability matrix (28 identifiers)

The identifier strings are Tusj compatibility names (D-IDS). The references do not use them.
They name media by nominal size, for example "62 mm × 29 mm" or "12 mm Dia". The second column
gives the reference media that each identifier's *name* corresponds to. That correspondence is
Prent's interpretation of the name [D]. It is not a Brother specification, and the maintainer
should confirm it (BR-Q02).

Legend: **D** = the reference lists this media for the family's models; **X** = the reference
explicitly excludes it; **—** = not listed in the reference (disposition unknown, §5).

| Identifier | Reference media (name correspondence [D]) | Form | V6-720 | V6-1296 | R102-720 | R101-720 | R100-1296 |
|---|---|---|---|---|---|---|---|
| `12` | 12 mm continuous | continuous | D | D | D | D | D |
| `18` | — none in any reference | — | — | — | — | — | — |
| `29` | 29 mm continuous | continuous | D | D | D | D | D |
| `38` | 38 mm continuous | continuous | D | D | D | D | D |
| `50` | 50 mm continuous | continuous | D | D | D | D | D |
| `54` | 54 mm continuous | continuous | D | D | D | D | D |
| `62` | 62 mm continuous | continuous | D | D | D | D | D (geometry inconsistent, BR-C02) |
| `62red` | — no two-colour media in any page-size table | — | — | — | — | — (two-colour *commands* documented, §4) | — |
| `102` | 102 mm continuous | continuous | X | D | — | — | D |
| `103` | 103 mm continuous | continuous | — | — | — | — | D; X for QL-1115NWB |
| `17x54` | 17 mm × 54 mm | die-cut | D | D | D | D | D |
| `17x87` | 17 mm × 87 mm | die-cut | D | D | D | D | D |
| `23x23` | 23 mm × 23 mm | die-cut | D | D | D | D | D |
| `29x42` | 29 mm × 42 mm | die-cut | — | — | D | D | D |
| `29x90` | 29 mm × 90 mm | die-cut | D | D | D | D | D |
| `39x90` | — none; the references list **38 mm × 90 mm** instead | — | — | — | — | — | — |
| `39x48` | 39 mm × 48 mm | die-cut | D | D | D | D | D |
| `52x29` | 52 mm × 29 mm | die-cut | D | D | D | D | D |
| `54x29` | 54 mm × 29 mm | die-cut | — | — | — | D | — |
| `60x86` | 60 mm × 86 mm | die-cut | — | — | D | D | D |
| `62x29` | 62 mm × 29 mm | die-cut | D | D | D | D | D (geometry inconsistent, BR-C02) |
| `62x100` | 62 mm × 100 mm | die-cut | D | D | D | D | D (geometry inconsistent, BR-C02) |
| `102x51` | 102 mm × 51 mm | die-cut | X | D | — | — | D |
| `102x152` | 102 mm × 152 mm | die-cut | X | D | — | — | D |
| `103x164` | 103 mm × 164 mm | die-cut | — | — | — | — | D; X for QL-1115NWB (BR-Q03) |
| `d12` | 12 mm Dia | round die-cut | D | D | D | D | D |
| `d24` | 24 mm Dia | round die-cut | D | D | D | D | D |
| `d58` | 58 mm Dia | round die-cut | D | D | D | D | D |

Sources: V6 §3.2.2 p.7–9 and §3.2.5 p.11–12 ("102 mm" continuous and "102 mm × 51/152 mm" are
stated as only for QL-1050/1060N, p.7 and p.9); QL600 §2.3.2 p.18–20 and §2.3.5 p.24; QL800
§2.3.2 p.17–20 and §2.3.5 p.23–24; QL1100 §2.3.2 p.17–20 and §2.3.5 p.23–24 (the 103 mm
exclusion mark for QL-1115NWB is on p.18 and p.23; see BR-Q03 for the die-cut table).

Observations:

- `62red` [U]: no raster reference gives geometry, a media type code or a status width for
  two-colour media. The QL800 reference defines two-colour raster commands without naming the
  media they are for. See §3.1 for what supplementary sources add. Q-04 is still only partly
  answered (BR-Q04).
- `39x90` [U]: no reference lists a 39 × 90 mm label. All four list 38 mm × 90 mm, which has
  no Tusj identifier. Whether `39x90` means the 38 × 90 mm label is **not** assumed (BR-Q02).
- `18` [U]: no reference lists 18 mm tape.
- Reference media without a Tusj identifier: 38 mm × 90 mm (all), 62 mm × 60 mm and
  62 mm × 75 mm (QL800 page-size table p.20 only, with no pin table entry), a 90 mm continuous
  width (QL1100 status table p.29 only, with no page-size or pin entry), and a masked-area round
  label variant (all). These are recorded for completeness. Under TC-ID-07 they need no Tusj
  disposition.
- DK product codes (Q-14) do not appear in any of the four references [M]. A mapping from
  identifier to DK code cannot be established from these documents.

### 3.1 DK-22251 (`62red`), from supplementary sources

- `BRO-WEB-QL800-SUPPLIES` lists **DK-22251** as a 62 mm continuous paper tape, 15.24 m long,
  printing **black/red on white**. It is the only two-colour roll on that page [M, web].
- `BRO-WEB-FAQ-2COLOUR` applies two-colour printing to QL-800, QL-810W and QL-820NWB. It says
  high-resolution mode cannot be used with two-colour printing, and that the driver's
  two-colour mode must be enabled when the black/red roll is loaded [M, web]. That is
  driver-level guidance. Its raster-level equivalent (expanded-mode bit and `w` planes, or `g`)
  is not stated [U].
- Name correspondence [D]: `62red` corresponds to DK-22251 (62 mm, continuous, black/red). This
  is consistent with Tusj's treatment of `62red` as endless two-colour (tusj-compatibility §3.3).
- Still undocumented [U]: printable width and pin offsets for DK-22251. Its physical width
  matches 62 mm tape, but D4-CONF forbids assuming that the 62 mm geometry applies. Also
  undocumented: the status media type and width reported for it, and which `w` plane is red.
  These stay BR-Q04 / BR-HW04.
- No supplementary source lists 18 mm tape or a 39 × 90 mm label. The consumables page examined
  listed only DK-22251.

## 4. Supported model and media combinations

"Documented combination" means: the model is named by a reference, and that reference lists the
media for the model's family without excluding it. This defines what Prent may later call
*supported* (subject to hardware verification and the open conflicts). It is not yet a support
claim.

| Model(s) | Documented media identifiers [D] | Count |
|---|---|---|
| QL-500, QL-550, QL-560, QL-570, QL-580N, QL-650TD, QL-700 | `12` `29` `38` `50` `54` `62` `17x54` `17x87` `23x23` `29x90` `39x48` `52x29` `62x29` `62x100` `d12` `d24` `d58` | 17 |
| QL-1050, QL-1060N | the 17 above + `102` `102x51` `102x152` | 20 |
| QL-600, QL-710W, QL-720NW | `12` `29` `38` `50` `54` `62` `17x54` `17x87` `23x23` `29x42` `29x90` `39x48` `52x29` `60x86` `62x29` `62x100` `d12` `d24` `d58` | 19 |
| QL-800, QL-810W, QL-820NWB | the 19 above + `54x29` | 20 |
| QL-1100, QL-1110NWB | `12` `29` `38` `50` `54` `62`\* `102` `103` `17x54` `17x87` `23x23` `29x42` `29x90` `39x48` `52x29` `60x86` `62x29`\* `62x100`\* `102x51` `102x152` `103x164` `d12` `d24` `d58` | 24 |
| QL-1115NWB | as QL-1100 minus `103` and `103x164` (BR-Q03) | 22 |
| QL-1100NWB | none (model undocumented) | 0 |

\* Listed, but the geometry in QL1100 is internally inconsistent (BR-C02). Implementation needs
a resolution first.

`18`, `39x90` and `62red` are documented for **no** model. Every other media identifier is
documented for at least one model.

The Tusj-referenced combinations (TC-ID-02, TC-ID-04):

| Combination | Result |
|---|---|
| `QL-820NWB` + `62`, `29`, `12`, `38`, `50`, `54`, `62x29` | documented |
| `QL-820NWB` + `102` | **not documented**: the QL800 reference has no 102 mm media (TC-ID-04 lists `102` as Tusj-referenced, but only as an endless width in a layout test) |
| `QL-820NWB` + `62red` | DK-22251 confirmed as a two-colour roll for the QL-800 series (§3.1); raster geometry and black-only encoding not documented (BR-Q04, BR-HW04) |
| `QL-700` + `62`, `29`, `12`, `38`, `50`, `54`, `62x29` | documented |
| `QL-700` + `102` | **explicitly excluded** (V6 p.7: 102 mm is only for QL-1050/1060N) |
| `QL-700` + `62red` | not documented: V6 defines no two-colour command |

## 5. Disposition rule proposed for undocumented combinations

**Decided (D7-Q05, 2026-12-05, issue #7):** supported combinations are accepted, unsupported
combinations are rejected, and unknown combinations are rejected by default. A future explicit
override for unknown combinations must never bypass known physical constraints or missing
critical protocol parameters; none is implemented in v0.1.0. The classification below is the
rule the Brother media registry applies. Under D4-CONF, conflicting items fall in the
"unknown" class. The rule is consistent with AGENTS.md §9 ("unknown capabilities must not be
represented as supported") and TC-ID-07/TC-ID-08:

- **X** (explicitly excluded) → *unsupported* on that model.
- **—** (not listed) → *unknown / unverified*: not offered as supported. It is distinguishable
  from an unknown identifier (TC-ID-08).
- Identifiers documented for no model (`18`, `39x90`, `62red`) → *known name, no documented
  specification*: kept so stored configurations still load (MG-01), and rejected at print time
  with an actionable error (R-01, R-03).

As implemented (#19, D19-IDS; extended to 12 models in #29): a combination is *supported* only
when the reference lists the media for the model **and** Prent implements the media's geometry
for the model's head family; a listed media that Prent does not implement is rejected as
*unknown* with that reason. Raster geometry may come from the drivers' output where it conflicts
with the documentation (D29-OEM, §9.4); media identification always comes from the reference.
`QL-700` + `102` is *unsupported*; `QL-820NWB` + `102` is *unknown* (D19-102).

## 6. Geometry

### 6.1 Units and rounding

- All dot values below are for 300 dpi in both directions [M]. Each reference notes that the
  dot counts differ in the 600 dpi high-resolution mode, without giving the 600 dpi values [M]
  (e.g. QL800 p.20–21). 600 dpi values are therefore [U] (BR-Q06).
- The references give mm and dot values side by side. Their dot values do **not** follow one
  rounding rule [D]: 12.7 mm → 150 dots is exact; 25 mm → 295 (25 × 300 / 25.4 = 295.28);
  1000 mm → 11811 (11811.02); 3000 mm → 35433 in V6 but 35434 in QL1100 (exact value 35433.07);
  25.4 mm → 301 in QL1100 (exact value 300). **Proposal:** treat the documented dot values as
  authoritative and do not recompute them from millimetres (TC-MD-05). Converting dots to mm
  for previews uses dots × 25.4 / 300 (or / 600 along the feed in high-resolution mode).
- The newer references round mm values to 0.1 mm. V6 gives 0.01 mm (for example 62 mm tape:
  61.98 mm in V6, 62.0 mm in QL800). The dot values are identical in both [D].

### 6.2 Alignment on the print head

For each media, the references give the number of head pins in the **left margin**, the
**print area** and the **right margin**. Their sum is the head width [M]. Prent's alignment
(TC-IM-13, D-Q16) places a printable-width image in the print-area pins and leaves the margin
pins blank [D]. Which end of the raster line the "left" margin is on is established per model:
Brother's **right** margin is at the first data byte: the implementation rule `H-RLM`
(D27-ORI), from the raster output of all 12 official driver sets [B], which put the right
margin at raster bit 0 on every asymmetric layout
([blackbox-reference.md §7](blackbox-reference.md#7-orientation-issue-25-reassessed-decision-d27-ori)).
The earlier derivation from the DK mechanics (§6.2.1, D25-MECH), which put the left margin at
the first byte, is superseded. For models outside the dataset it is not established. See
BR-C03 and [raster-protocol.md §3](../../reference/brother-ql/raster-protocol.md#3-raster-rows-and-bit-order).

Continuous tape, pins as left / printable / right [M]:

| Identifier | Tape width, dots | 720-pin head (V6-720, R102-720, R101-720) | 1296-pin head, V6-1296 | 1296-pin head, R100-1296 |
|---|---|---|---|---|
| `12` | 142 | 585 / 106 / 29 | 1116 / 106 / 74 | 1116 / 106 / 74 |
| `29` | 342 | 408 / 306 / 6 | 940 / 306 / 50 | 940 / 306 / 50 |
| `38` | 449 | 295 / 413 / 12 | 827 / 413 / 56 | 827 / 413 / 56 |
| `50` | 590 | 154 / 554 / 12 | 686 / 554 / 56 | 686 / 554 / 56 |
| `54` | 636 | 130 / 590 / 0 | 662 / 590 / 44 | 662 / 590 / 44 |
| `62` | 732 | 12 / 696 / 12 | 544 / 696 / 56 | 544 / 696 / **44** (sums to 1284, BR-C02) |
| `102` | 1200 | — | 76 / 1164 / 56 | 76 / 1164 / 56 |
| `103` | 1224 | — | — | 58 / 1200 / 38 |

Width offset (blank tape between the tape edge and the print area) is 18 dots for every
continuous width, except 23 dots for `54` and 12 dots for `103` [M] (V6 p.7; QL800 p.17–18;
QL1100 p.17–18).

Die-cut and round labels, pins as left / printable / right [M]:

| Identifier | 720-pin head | 1296-pin head, V6-1296 | 1296-pin head, R100-1296 |
|---|---|---|---|
| `17x54`, `17x87` | 555 / 165 / 0 | 1087 / 165 / 44 | 1087 / 165 / 44 |
| `23x23` | 442 / 236 / 42 | 976 / 236 / 84 | **975 / 236 / 85** (differs by one pin, BR-C04) |
| `29x42` | 408 / 306 / 6 (R102, R101 only) | — | 940 / 306 / 50 |
| `29x90` | 408 / 306 / 6 | 940 / 306 / 50 | 940 / 306 / 50 |
| `39x48` | 289 / 425 / 6 | 821 / 425 / 50 | 821 / 425 / 50 |
| `52x29` | 142 / 578 / 0 | 674 / 578 / 44 | 674 / 578 / 44 |
| `54x29` | 59 / 602 / 59 (R101 only) | — | — |
| `60x86` | 24 / 672 / 24 (R102, R101 only) | — | 556 / 672 / 68 |
| `62x29`, `62x100` | 12 / 696 / 12 | 544 / 696 / 56 | **554** / 696 / 56 (sums to 1306, BR-C02) |
| `102x51`, `102x152` | — | 76 / 1164 / 56 | 76 / 1164 / 56 |
| `103x164` | — | — | 58 / 1200 / 38 |
| `d12` | 513 / 94 / 113 | 1046 / 94 / 156 | 1046 / 94 / 156 |
| `d24` | 442 / 236 / 42 | 975 / 236 / 85 | 975 / 236 / 85 |
| `d58` | 51 / 618 / 51 | 584 / 618 / 94 | 584 / 618 / 94 |

Every row sums to its head width except the three marked BR-C02 [D].

Sources: V6 §3.2.5 p.11–12; QL600 p.24; QL800 p.23–24; QL1100 p.23–24.

#### 6.2.1 DK roll registration and label exit (shared mechanical properties)

*Added 2026-12-06 (issue #25), maintainer decision D25-MECH.* Recorded once for the QL DK
family, not per model:

- **Registration.** DK rolls of every width are registered against one common reference edge,
  on the **left** seen from the front of the printer, facing the output slot. Narrow media
  therefore lie against that edge. Observed directly by the maintainer on a QL-820NWB with a
  62 mm roll and a narrower roll for comparison, consistent with Brother's roll-installation
  illustration for QL-810W/820NWB. The images were reviewed in issue #25 and are not committed;
  the copies shown had passed through an image tool, so the original manual page and camera
  file are to be recorded later.
- **Exit.** Labels leave the printer **printed side down**, backing up. Observed directly by
  the maintainer on the same printer.
- **Consequence [D].** The small documented margin of a narrow medium lies at the reference
  edge, because the print area must lie on the tape (for example `29`: tape 342 dots, margins
  408 and 6 pins). Which raster-line end that edge is still depends on the model's byte order,
  established per model by BR-HW01. For QL-820NWB (first byte on the right in the reading
  position, [H]) the reference edge is the last-byte end, so Brother's "left" margin is at the
  first byte (`H-L…`). **Superseded by D27-ORI (2026-12-06):** the official drivers place the
  print area of narrow media against the *right* margin at the first byte (BR-C21), with the
  export's coordinates confirmed (BR-Q18). `H-RLM` is the implementation rule; the OEM raster
  output is the reference, whatever the head's physical orientation. The registration and exit
  observations stay on record.

The maintainer treats these as the common arrangement of QL printers with DK rolls (D25-MECH).
They are not re-investigated per model; raster byte and bit order are.
### 6.3 Die-cut label dimensions

Label length, printable length and length offset (the blank label stock before and after the
print area, along the feed), in dots at 300 dpi [M]:

| Identifier | Label width | Label length | Printable width × length | Length offset | Sources |
|---|---|---|---|---|---|
| `17x54` | 201 | 636 | 165 × 566 | 35 | all |
| `17x87` | 201 | 1026 | 165 × 956 | 35 | all |
| `23x23` | 272 | 272 | 236 × 202 | 35 | all |
| `29x42` | 342 | 495 | 306 × 425 | 35 | QL600, QL800, QL1100 |
| `29x90` | 342 | 1061 | 306 × 991 | 35 | all |
| `39x48` | 461 | 565 | 425 × 495 | 35 | all |
| `52x29` | 614 | 341 | 578 × 271 | 35 | all |
| `54x29` | 638 | 341 | 602 × 271 | 35 | QL800 |
| `60x86` | 708 | 1024 | 672 × 954 | 35 | QL600, QL800, QL1100 |
| `62x29` | 732 | 341 | 696 × 271 | 35 | all |
| `62x100` | 732 | 1179 | 696 × 1109 | 35 | all |
| `102x51` | 1200 | 596 | 1164 × 526 | 35 (V6) / **36** (QL1100, BR-C05) | V6, QL1100 |
| `102x152` | 1200 | 1804 | 1164 × 1660 | 72 | V6, QL1100 |
| `103x164` | 1224 | 1941 | 1200 × 1822 | 59 | QL1100 |
| `d12` | 142 | 142 | 94 × 94 | 24 | all |
| `d24` | 284 | 284 | 236 × 236 | 24 | all |
| `d58` | 688 | 688 | 618 × 618 | 35 | all |

Width offsets are 18 dots for rectangular die-cut labels except `103x164` (12 dots), and 24, 24
and 35 dots for `d12`, `d24` and `d58` [M].

Consistency checks [D]: label length = printable length + 2 × length offset holds for every row
except `102x51` in QL1100 (526 + 2 × 36 = 598 ≠ 596) and `103x164` (1822 + 2 × 59 = 1940,
one less than 1941).

The status packet reports die-cut media as integer millimetres (width, length). These values are
in [status-and-transports.md §1.3](../../reference/brother-ql/status-and-transports.md#13-media-fields).

### 6.4 Feed (margin) on continuous tape

- Continuous tape: the margin (feed) amount is set by `ESC i d` and can range from **35 to 1500
  dots** (3 mm to 127 mm) [M] (V6 §3.2.3 p.10; QL600 §2.3.3 p.21; QL800 §2.3.3 p.20; QL1100
  §2.3.3 p.20). The references' example sends 35 dots. The newer references say the margins are
  added at the beginning and the end of the printed length [M] (e.g. QL800 §2.3.5 p.22).
- Die-cut labels: the margin command value must be **0**. The physical blank is the label's
  length offset (§6.3) [M] (QL600/QL800/QL1100 §2.3.3; V6 §3.2.3 p.10 and `ESC i d` p.22).
- V6 adds two model-specific notes for die-cut media that do not agree with each other [U]
  (BR-C07). On p.10, 35 dots is specified for **12 mm Dia** on QL-500/550/560/570/580N/700. On
  p.22, 35 dots is specified for QL-550/560/570/580N/700 without naming a label.
- V6 notes that these models cannot set the feed amount per mode [M] (p.22). The sentence is
  not explained further [U].

Answer to Q-12 (decided, D4-FEED): the feed follows the documented model-specific semantics.
On continuous tape it is a job parameter in the range 35–1500 dots, with 35 the documented
minimum and the references' example. Tusj's `feed_px = 35` (§7) equals that minimum [D]. On
die-cut media the command value is 0, and the label's length offset is the physical blank. The
V6 exceptions in BR-C07 are applied only once BR-HW10 resolves them. They are not guessed.
*Superseded by D35-FEED (issue #35, 2026-12-07):* the official drivers of QL-550, QL-570,
QL-580N and QL-700 send 0 on every captured fixed-length page (50 observations [B]); Prent sends
0 on these models too. The V6 text above stays on record.

### 6.5 Minimum and maximum length

Given per model in §2 [M]. Additional facts:

- Die-cut and round labels have a fixed length (the label) [M].
- The minimum and maximum are for continuous tape at 300 dpi along the feed [M]. The values for
  600 dpi mode are not given [U] (BR-Q06).
- Whether the minimum length includes the feed margins is not stated [U] (BR-Q07). This affects
  TC-IM-05 padding: Tusj pads the *image* to the minimum and adds feed outside it.
- What a printer does with a raster shorter than the minimum, or longer than the maximum, is not
  documented [U]. Prent should validate before sending (TC-IM-03, TC-IM-05).

## 7. Comparison with Tusj's regression observations (§5.4)

All [T] values match the documented values. Details and nuances are in
[findings.md §4](findings.md#4-tusj-regression-observations-compared).

## 8. Black-box observations of the official drivers

[blackbox-reference.md](blackbox-reference.md) reviews 624 observations [B] of 12 official
Brother Linux driver sets (QL-550, QL-570, QL-580N, QL-650TD, QL-700, QL-1050, QL-1060N,
QL-800, QL-810W, QL-820NWB, QL-1100, QL-1110NWB). Every media documented in §4 for those
models was observed. The drivers agree with the pin tables in §6.2 and the die-cut lengths in
§6.3 except BR-C22 (`54x29`), BR-C23 (`60x86` length), BR-C24 (`29x42` length), BR-C25
(`102` continuous on 1296-pin heads), BR-C26 (103 mm on the QL-1050/1060N drivers), BR-C02 and
BR-C04. Their margin side decided the orientation rule (BR-C21, D27-ORI)
([findings.md §1](findings.md#1-conflicts-and-defects-in-the-references)). [B] changes no
disposition in §4 and §5: a page a driver offers is not a documented combination, and a page
it lacks is not an exclusion (D27-NOINFER). Issue #29 checks every implemented geometry against
the observations and, under D29-OEM, takes the raster geometry of BR-C02, BR-C04 and BR-C22 to
BR-C25 from them; the documented values above stay on record (§9.4).

## 9. Catalogue (issue #29)

*Added 2026-12-06; revised the same day with maintainer decisions D29-Q02 and D29-OEM
([findings.md §0](findings.md#0-maintainer-decisions-2026-12-05)).* Prent's catalogue covers the
12 models whose official driver output is in the black-box reference dataset
([blackbox-reference.md §13](blackbox-reference.md#13-catalogue-expansion-issue-29)). The rule
separates two questions:

- **Media identification.** A media is offered on a model only when the model's reference lists
  it (§3, §4). A page that a driver offers does not identify a media (D27-NOINFER).
- **Raster geometry** (print-area pins and printable length). The family's documented geometry,
  where the model's driver output [B] reproduces it under `H-RLM`. Where the two conflict, the
  consistent, model-specific driver output takes precedence (D29-OEM). The documented values
  stay on record (§6, §9.4). Physical media data (tape and label sizes, offsets) stays as
  documented. Driver geometry is **not** evidence of a physical hardware limit.

No value is carried over from another family, reference or model.

### 9.1 Models

| Family | Reference | Models | Head pins | Min / max continuous length, dots |
|---|---|---|---|---|
| V6-720 | V6 | QL-550, QL-650TD | 720 | 295 / 11811 |
| V6-720 | V6 | QL-570, QL-580N, QL-700 | 720 | 150 / 11811 |
| V6-1296 | V6 | QL-1050, QL-1060N | 1296 | 295 / 35433 |
| R101-720 | QL800 | QL-800, QL-810W, QL-820NWB | 720 | 150 / 11811 |
| R100-1296 | QL1100 | QL-1100, QL-1110NWB | 1296 | 301 / 35434 |

Each profile records its reference's capabilities (two-colour, compression, cutter commands) and
job framing (invalidate count, `ESC i a`, `ESC i !`, `ESC i A`, `ESC i K`, `M`) from
[raster-protocol.md](../../reference/brother-ql/raster-protocol.md) §1.1, §1.2, §4.3 and §6, and the die-cut margin value
(§6.4: 0 on every model; on QL-550, QL-570, QL-580N and QL-700 from driver output [B],
D35-FEED, issue #35). Every model
carries `raster_orientation` = `H-RLM` (D27-ORI).

Not catalogued: QL-500, QL-560, QL-600, QL-710W, QL-720NW and QL-1115NWB (documented, but not in
the dataset, so D27-ORI does not cover them; QL-600 to QL-720NW also BR-C01), and QL-1100NWB
(undocumented, BR-Q01).

### 9.2 Media and name correspondence

All 25 documented media are implemented: `12`, `29`, `38`, `50`, `54`, `62`, `102`, `103`,
`17x54`, `17x87`, `23x23`, `29x42`, `29x90`, `39x48`, `52x29`, `54x29`, `60x86`, `62x29`,
`62x100`, `102x51`, `102x152`, `103x164`, `d12`, `d24`, `d58`. Their physical sizes are the
references' nominal names in millimetres; round labels have the diameter as width and length.
The name correspondence is approved (D19-Q02, D29-Q02); the drivers' page names agree with it.
`18`, `39x90` and `62red` stay without specification.

`103` and `103x164` take width **104** in `ESC i z` (`MediaGeometry.print_information_width_mm`,
raster-protocol.md §2 [D] from QL1100's example and status table [M]); every other media sends
its nominal width.

### 9.3 Supported combinations: 233

| Models | Supported media | Count per model |
|---|---|---|
| QL-550, QL-570, QL-580N, QL-650TD, QL-700 | the 17 V6-720 media of §4 | 17 |
| QL-1050, QL-1060N | the 17 + `102` `102x51` `102x152` | 20 |
| QL-800, QL-810W, QL-820NWB | the 17 + `29x42` `54x29` `60x86` | 20 |
| QL-1100, QL-1110NWB | the 24 media of §4 | 24 |

5 × 17 + 2 × 20 + 3 × 20 + 2 × 24 = **233** (before #29: 2 × 7 = 14). Every documented
combination of a catalogued model is supported. The Tusj combinations of §4 are unchanged.

Every supported combination is covered by applicable observations of the model's own driver,
and the tests check that the catalogue supports exactly the combinations the model's reference
identifies.

### 9.4 Raster geometry from the driver output

D29-OEM resolved these discrepancies from the captures, which agree across every model and
pattern concerned. Documented values are preserved here and in §6; pins are left / print /
right in the references' naming, with Brother's "right" margin at the first data byte (`H-RLM`).

| Finding | Family (models) | Media | Documented [M] | Prent, from [B] | Physical data kept as documented |
|---|---|---|---|---|---|
| BR-C22 | R101-720 (QL-800, QL-810W, QL-820NWB) | `54x29` | 59 / 602 / 59 | 54 / 596 / 70 | label 638 × 341, offsets 18 and 35 |
| BR-C23 | R101-720; R100-1296 (QL-1100, QL-1110NWB) | `60x86` | printable length 954 | 944 | label length 1024, length offset 35 |
| BR-C24 | R101-720; R100-1296 | `29x42` | printable length 425 | 426 | label length 495, length offset 35 |
| BR-C25 | V6-1296 (QL-1050, QL-1060N); R100-1296 | `102` | 76 / 1164 / 56 | 76 / 1146 / 74 | tape 1200, width offset 18 |
| BR-C02 | R100-1296 | `62` | 544 / 696 / 44 (sums to 1284) | 544 / 696 / 56 | tape 732, width offset 18 |
| BR-C02 | R100-1296 | `62x29`, `62x100` | 554 / 696 / 56 (sums to 1306) | 544 / 696 / 56 | label sizes and offsets |
| BR-C04 | R100-1296 | `23x23` | 975 / 236 / 85 | 976 / 236 / 84 | label 272 × 272 |

The families record these media in `HeadFamily.observed_geometry` with their findings. The
documented physical sizes no longer add up with the driver print area (for example
596 + 2 × 18 ≠ 638); the tests list these exceptions.

Not resolved, by the same principle:

| Finding | Combination | Why it stays *unknown* |
|---|---|---|
| BR-C26 | `103`, `103x164` on QL-1050, QL-1060N | The drivers' raster geometry is observed (56 at the first byte, 1164 wide), but V6 does not identify 103 mm media, nor their `ESC i z` and status width. Media identification stays with the documentation |
| BR-C23, BR-C24 (cross-reference) | `29x42`, `60x86` on QL-700 | The QL-700 driver offers the pages, but V6 does not list them |

Documented inconsistencies that affect no raster data are kept as each family's reference gives
them (§6.1, documented dots authoritative): BR-C05 (`102x51` length offset 36 on R100-1296) and
BR-C20 (`103x164` label length 1941 against 1822 + 2 × 59).

### 9.5 Evidence per property

| Property | Evidence |
|---|---|
| Media identification per model; head width, raster line bytes; tape and label sizes, offsets; length limits, margin ranges, command applicability, compression and two-colour capability; pin layouts and printable lengths outside §9.4 | Documented [M], per reference and page (§1, §2, §6; raster-protocol.md) |
| `ESC i z` width 104 for 103 mm; cutter presence from command support | Derived [D] |
| Identifier-to-media correspondence | [D], approved by the maintainer (D19-Q02, D29-Q02) |
| Placement of the print area in raster data (`H-RLM`), printable width and length of every supported combination, continuous output without padding; the §9.4 geometry | Black-box-observed [B]: the official drivers' raster output for the same model |
| Feed order, column-0 end and bit order on QL-820NWB with 62 mm tape | Hardware-verified [H] (D25-ORI) |

Nothing else is hardware-verified. No combination on the 10 added models, and none of the §9.4
geometry, has been printed.

### 9.6 Limitations

- ~~Die-cut and round media are catalogued and prepared, but not encoded (issue #23 scope).~~
  Resolved in issue #35 (architecture decision 54) on all 12 models (D35-FEED). `ESC i z`
  sends the nominal size, as the drivers do (D35-LEN); width 104 for 103 mm media follows
  QL1100's example [M] and the drivers' output [B] (D35-W104).
- ~~QL-550 jobs are rejected by the encoder; QL-650TD auto cut cannot be requested.~~
  Resolved in issue #31 (architecture decision 52): neither model receives a cutter command its
  reference does not define; auto cut after every label is encoded on both, and only settings
  that would need the missing command are rejected.
- QL-570 and QL-650TD compression is *unknown* (BR-C13; serial only), never sent. The seven
  models with documented TIFF compression are compressed on request (issue #33).
- 600 dpi mode, two-colour output and multi-page jobs are out of scope.
