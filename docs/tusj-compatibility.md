# Tusj compatibility requirements

Status: **approved** by the project maintainer on 2026-12-04, with the decisions recorded in
§1.4 (issue [#3](https://github.com/eiaro/prent/issues/3)). Nothing in this document is
implemented. It records what Tusj relies on today, so that Prent
can replace `brother-ql-next` in Tusj
([eiaro/tusj#14](https://github.com/eiaro/tusj/issues/14)) without regressions.

Issue [#4](https://github.com/eiaro/prent/issues/4) (2026-12-05) added the outcome of the
manufacturer-documentation questions to §9, the decisions in §1.4 (D4-…), requirements TC-CN-14
and TC-PJ-08, risks R-17 to R-20, questions Q-18 to Q-22, and §12. The maintainer approved
these additions on 2026-12-05.

Issue [#7](https://github.com/eiaro/prent/issues/7) (2026-12-05) recorded decisions D7-Q05,
D7-DEF, D7-EXEC and D7-FEED in §1.4. The core types that serve these requirements are mapped in
[api.md](api.md#requirement-traceability). The domain types alone do not satisfy any
requirement end to end.

Issue [#11](https://github.com/eiaro/prent/issues/11) (2026-12-05) recorded decisions D11-PORT,
D11-STRICT, D11-CERT and D11-TMO in §1.4 and updated the wording of TC-CN-04. Connection
parsing is implemented; the concrete transports are not.

Issue [#41](https://github.com/eiaro/prent/issues/41) (2026-12-07) reviewed every mandatory
requirement against the production `brother_ql_raster` driver and the public `Printer` API.
The result, with the remaining gaps, is in §13. This document itself still records only what
Tusj requires; §13 is the current implementation status.

The requirements are numbered so that later Prent issues and tests can refer to them. Each one
traces to the Tusj source that creates the need for it.

## 1. Scope and method

### 1.1 Tusj revisions reviewed

| Ref | Commit | Date | Role |
|---|---|---|---|
| `release/v0.4.0` (GitHub `eiaro/tusj`) | `8c04d1f1364fe53c6b994c207b2620beaac59b92` | 2026-12-04 | **Primary compatibility target** |
| `main` (GitHub `eiaro/tusj`) | `06f75a5985e7a5790b2454bbe3d0ffb82aa8420d` | 2026-12-04 | Reviewed. `release/v0.4.0` is `main` plus three commits |
| `v0.3.0` (tag) | `da3c1bea248d21053afe364829993d7c406143e8` | — | Compared for upgrade paths only |

The three commits on `release/v0.4.0` that are not on `main` (`96080e6`, `f5f814b`,
`8c04d1f`) change licensing, packaging and container distribution only. None of them touches
the printer integration. Between `v0.3.0` and `v0.4.0` the printer integration changed only in
how a printer is chosen (`printers.resolve`, per-label-type defaults) and in the persistent
print history (`jobs.py`). The driver code and the media model are unchanged.

The local checkout at `D:/projects/tusj` is on `main` at `15c63d4` (the v0.3.0 merge). It is
older than GitHub `main` and has no `release/v0.4.0` branch. It was not modified. The
revisions above were read from a separate read-only clone of `https://github.com/eiaro/tusj`.

Line references below (`file:line`) are to `release/v0.4.0` at `8c04d1f`, with paths relative
to the Tusj repository root.

### 1.2 What was inspected

- Printer integration: `backend/printers.py`, `backend/media.py`, `backend/main.py` (printer,
  preview, print, reprint and status endpoints), `backend/jobs.py`.
- Code that consumes media geometry: `backend/label.py`, `backend/layout.py`,
  `backend/design.py`, `backend/plugin_api.py`, `backend/builtin_plugins/designs.py`,
  `backend/bundled_plugins/*/plugin.py`, `backend/symbols.py`.
- Network discovery: `backend/discovery.py`.
- Configuration: `config.example.yaml`, the legacy-config migration in `backend/printers.py`.
- Frontend contracts: `frontend/src/PrinterEditor.svelte`, `Settings.svelte`,
  `LabelPreview.svelte`, `JobLog.svelte`, `App.svelte`, `api.js`, `locales/en.js`.
- Documentation: `README.md`, `ROADMAP.md`, `CHANGELOG.md`, `THIRD_PARTY_NOTICES.md`,
  `docs/usb-printers.md`, and Tusj issue #14.
- Tests: `backend/tests/conftest.py`, `test_printers.py`, `test_layout.py`, `test_jobs.py`,
  `test_designs.py`, `test_discovery.py`, `test_inventree.py`, `test_installer_usb.py`.
- USB installer: `scripts/raspberry-pi/usb.sh`.

### 1.3 Provenance boundaries

Tusj's own source code is MIT-licensed (`LICENSE`, `THIRD_PARTY_NOTICES.md`). It was read as a
statement of **what Tusj needs**, following [provenance.md](provenance.md).

The source code, documentation, internal definition tables and technical specification tables
of the `brother-ql-next` 0.12.0 package (GPL-3.0-only) were **not** inspected. As approved in
§1.4, the installed package was used only as a **black box**, through the public calls Tusj
itself makes, for two purposes:

- listing the model and media identifier *strings* it offers to Tusj users (§3.5);
- observing whether given input images produce identical output, to characterise its threshold
  behaviour (§5.5). Output bytes were compared for equality only. They were never decoded,
  stored or committed.

No implementation logic, specification value or output of the package is copied into Prent.
All implementation specifications come from manufacturer documentation (issue #4). Where Tusj's
behaviour depends on other internals of the library, this document says so and leaves the
question open (§9).

A few numbers that come from Tusj's own MIT test assertions are recorded in §5.4 as *regression
observations*. They show what Tusj's test suite will check after migration. They are **not**
specifications, and Prent must not adopt them as source values. The values Prent uses come
from manufacturer documentation (issue #4). If those values disagree with Tusj's assertions,
the disagreement is recorded as a migration item, not settled by copying the numbers. The
maintainer approved this use on 2026-12-04.

### 1.4 Maintainer decisions (2026-12-04)

| Ref | Decision |
|---|---|
| D-Q01 | Use the installed `brother-ql-next` package strictly as a black-box compatibility reference through its public API, to inventory the model and media identifiers shown to Tusj users. Do not inspect or copy implementation code, internal definition tables or technical specification tables. Derive every implementation specification independently from manufacturer documentation (#4). Document the procedure, the dependency version and the provenance. Done in §3.5 and [provenance.md](provenance.md). |
| D-Q05 | Prent uses an explicitly documented **normalised luminance threshold τ in [0.0, 1.0]**. A pixel whose luminance is below τ becomes black. Transparent pixels are composited against white before conversion. `brother-ql-next` `threshold=70` must not be assumed to equal τ = 0.7. Establish the existing behaviour by black-box tests with synthetic grey and anti-aliased images, and record it as compatibility requirements without copying implementation logic. Done in §5.5. |
| D-Q16 | Prent owns printer-specific image preparation, including minimum-length padding and alignment. Preview and printing share the same preparation logic. The eventual API must prevent unintended double transformation or padding. |
| MG-01 | Preserve valid existing configurations and user-visible identifiers. |
| MG-02 | Validate model and media compatibility explicitly. |
| MG-03 | Do not silently change physical print geometry. |
| MG-04 | Distinguish failures before submission from ambiguous failures during or after submission. |
| MG-05 | Never claim physical print completion without sufficient evidence. |
| MG-06 | Do not automatically retransmit ambiguous submissions. |
| MG-07 | Existing implementation defects in Tusj or `brother-ql-next` are **not** mandatory compatibility requirements. Prent does not reproduce them (see §8). |
| MG-08 | The numbers taken from Tusj's own tests (§5.4) are approved as regression observations, not as authoritative implementation specifications. |

**Final decisions, approved with PR #5 (2026-12-04):**

| Ref | Decision |
|---|---|
| D-BB | The provenance record for the black-box identifier inventory and the threshold observations is approved, within its documented scope ([provenance.md](provenance.md)). |
| D-Q17 | Luminance is obtained with Pillow's documented `"L"` mode conversion, which gives integer greyscale intensity *L* from 0 to 255. Q-17 is resolved. |
| D-T180 | The **Tusj-compatible threshold is exactly τ = 180/255**. Pixels with *L*/255 < 180/255, that is *L* ≤ 179, are black. This is an explicit Tusj compatibility setting that Tusj passes. It is **not** necessarily Prent's universal default, which the API work decides separately. |
| D-IDS | The 19 model and 28 media identifiers in §3.5 are compatibility targets. Manufacturer documentation (#4) establishes which combinations and capabilities are actually supported. `QL-1100NWB` and `QL-1115NWB` are added to the candidate model list in AGENTS.md §13, without any claim of implemented support. |

**Issue #4 decisions (2026-12-05).** Full text in
[protocols/brother/findings.md §0](protocols/brother/findings.md#0-maintainer-decisions-2026-12-05).

| Ref | Decision |
|---|---|
| D4-PV | Independent implementation of functional interfaces from public manufacturer documentation is approved ([provenance decision 5](provenance.md#5-manufacturer-protocol-documentation-for-functional-interfaces)). The contractual uncertainty is accepted as project risk. No Brother licence or legal clearance is claimed. |
| D4-CMP | Compression is *disabled*, *preferred* or *required*. **Tusj uses *preferred*.** Where compression is unsupported, it falls back to uncompressed encoding. |
| D4-PRT | `printed` only on sufficient printer evidence. Incomplete confirmation keeps the uncertainty (`sent` / `unknown`). |
| D4-SENT | Write-only transports report `sent`. |
| D4-ORI | Raster orientation is resolved with independently generated asymmetric hardware test patterns. |
| D4-1100NWB | `QL-1100NWB` stays an unresolved compatibility identifier, with no invented alias. |
| D4-9100 | TCP port 9100 is a configurable compatibility default unless manufacturer documentation establishes it. |
| D4-DEV | Linux device-file status is optional and does not block v0.1.0. |
| D4-FEED | The 35-dot feed margin follows the documented model-specific semantics. |
| D4-CONF | Conflicting manufacturer specifications are not resolved by guessing. |

**Issue #7 decisions (2026-12-05).** Full text of D7-Q05 in
[protocols/brother/findings.md §0](protocols/brother/findings.md#0-maintainer-decisions-2026-12-05);
the others in [architecture.md](architecture.md#architectural-decisions) (decisions 18, 20, 21).

| Ref | Decision |
|---|---|
| D7-Q05 | Model/media compatibility (BR-Q05): supported combinations are accepted; unsupported and unknown combinations are rejected. No override in v0.1.0; a future explicit override must never bypass known physical constraints or missing critical protocol parameters. |
| D7-DEF | Prent's default threshold is exactly τ = 1/2 and its default cut mode is `NONE`. Tusj passes τ = 180/255 (D-T180) and `EACH_LABEL` explicitly. |
| D7-EXEC | Print execution contract direction for the driver contract issue: failures known to occur before submission may raise; operational failures after submission may have begun normally return a `PrintResult` (TC-ST-04, R-05, R-06). See [architecture.md](architecture.md#print-execution-contract-decision-20). |
| D7-FEED | Feed and margin are resolved by the driver from media, model and options, with no universal feed-margin field. TC-MD-02 stays open. See [architecture.md](architecture.md#feed-and-margin-decision-21). |

**Issue #11 decisions (2026-12-05).** Architecture decisions 33 to 40 are approved; details in
[architecture.md](architecture.md#architectural-decisions) and
[transport-development.md](transport-development.md).

| Ref | Decision |
|---|---|
| D11-PORT | `tcp://host:` (empty port) is accepted and means the default port 9100, as in Tusj. The identifier is kept unchanged. |
| D11-STRICT | Approved exceptions to TC-CN-04, recorded as intentional validation improvements: non-ASCII digits in TCP ports, non-ASCII digits in `file:///dev/usb/lpN` identifiers, and host name labels longer than 63 characters are rejected. IPv6 is not implemented in #11 and the design does not preclude it. |
| D11-CERT | Transport errors use conservative, connection-scoped submission states. No per-call transfer metadata is added unless a concrete driver needs it. Transport contract violations are distinct from operational errors and never weaken submission certainty. |
| D11-TMO | Timeout defaults connect 5 s, write 10 s, read 5 s are provisional, general-purpose values, not hardware-verified printer values. Printer processing deadlines stay separate from transport I/O timeouts. Timeouts are set at driver construction; no driver contract version 2 and no per-printer timeouts in #11. |

**Issue #19 decisions (2026-12-05).** Full text in
[protocols/brother/findings.md §0](protocols/brother/findings.md#0-maintainer-decisions-2026-12-05).

| Ref | Decision |
|---|---|
| D19-SCOPE | Driver identifier `brother_ql_raster`; model profiles for QL-700 and QL-820NWB; monochrome media `12`, `29`, `38`, `50`, `54`, `62`, `62x29`; 300 × 300 dpi only. |
| D19-IDS | The complete inventory is kept; documented identifiers are distinguished from implemented ones; known identifiers are never reported as unknown; specification data alone is not operational support. |
| D19-102 | `QL-700` + `102` is unsupported; `QL-820NWB` + `102` stays unknown. |
| D19-Q02 | The name correspondence of the seven initial media is approved; no alias for `QL-1100NWB`, `18` or `39x90`; `62red` and two-colour output are deferred. |
| D19-GEO | Physical media separate from model geometry; head width is not printable width; Brother parameters stay in the Brother package; BR-C07 stays unresolved for feed and encoding; orientation is not guessed (BR-HW01). |

**Issue #21 decisions (2026-12-05).** Full text in
[protocols/brother/findings.md §0](protocols/brother/findings.md#0-maintainer-decisions-2026-12-05)
and architecture decisions 48 and 49.

| Ref | Decision |
|---|---|
| D21-PIL | Pillow `>=10.4.0` is the optional extra `prent[image]`, outside `prent.core`; `import prent` works without it. |
| D21-MONO | Alpha composited over opaque white, Pillow's `"L"` conversion, the exact `Threshold` rule, mode `"1"` output, no dithering, no implicit resize, rotation or crop; unsupported inputs rejected. Default τ = 1/2; Tusj uses `Threshold.from_luminance(180)`. |
| D21-GEO | Width must equal the printable width; continuous labels over the maximum are rejected and those under the minimum centred in white padding, odd extra row at the bottom (amended from bottom padding, a withdrawn specification error); die-cut images must match the printable width and length. No head alignment or byte order (BR-HW01); BR-C07 does not block preparation. |
| D21-INT | The prepared monochrome image is the authoritative logical content for preview and encoding and is independent of the input. No `PreparedJob` with placeholder payloads; no incomplete driver is registered. |

## 2. How Tusj uses the printer library today

```text
HTTP request ─▶ main.render_label ─▶ LabelType.render(media) ─▶ RGB image (width = printable dots)
                                     │
                                     └▶ driver.prepare(image)  (pads short endless labels)
                    preview: PNG + X-Label-*-Mm headers from Media.dimensions()
                    print:   jobs.begin ─▶ printers.print_image (per-printer lock)
                               ─▶ BrotherQLDriver.print: convert(...) then send(...)
                               ─▶ {"status": "sent" | "printed"} or AppError ─▶ jobs.finish
```

Tusj calls the GPL library in five places:

| Use | Tusj location | Library facility |
|---|---|---|
| Enumerate model identifiers | `backend/printers.py:147-148` | model registry |
| Enumerate media, look up media geometry | `backend/printers.py:151-164`, `backend/media.py:30-44` | label registry |
| Minimum print length per model | `backend/printers.py:205` | model registry |
| Encode the raster job | `backend/printers.py:217-221` | raster encoder and image conversion |
| Send the job and read the outcome | `backend/printers.py:222-235` | backends (network, PyUSB, Linux kernel device) |

Everything else (configuration, validation of connection strings, printer selection, network
discovery over SNMP, per-printer queueing, print history, the file "printer", preview headers)
is Tusj code. Under AGENTS.md §18 it stays in Tusj.

## 3. Identifier inventory

### 3.1 Driver identifiers (Tusj configuration)

| Tusj value | Meaning | Source |
|---|---|---|
| `brother_ql` | Brother QL printer through the printer library | `backend/printers.py:36`, `config.example.yaml:8` |
| `file` | Tusj "Save as image" printer; writes PNGs, no printer library | `backend/printers.py:263-274` |

These are Tusj configuration keys. Tusj maps them to its own drivers. Prent's driver identifier
for the Brother QL raster driver is `brother_ql_raster` (architecture decision 31, maintainer
decision 2026-12-05). It does not have to match Tusj's `brother_ql`, because the mapping stays
in the Tusj integration layer.

### 3.2 Model identifiers referenced by Tusj

| Identifier | Where Tusj references it | Why it matters |
|---|---|---|
| `QL-820NWB` | `config.example.yaml:10`, legacy-config default `backend/printers.py:55`, `conftest.py:14`, `test_printers.py:26-44,320`, `test_jobs.py:262-264`, `test_discovery.py`, `PrinterEditor.svelte:25` | Default model, network hardware target in tusj#14 |
| `QL-700` | `test_printers.py:53`, `docs/usb-printers.md`, `README.md:63`, `ROADMAP.md:24`, `test_installer_usb.py` | Maintainer's USB hardware, verified with Tusj over USB |
| `QL-500` | `test_printers.py:320` | Tested as a model with a longer minimum print length |

`QL-9000` appears in `test_printers.py:61` as an identifier that must be **rejected**
(`unknown_model`). `PT-P700` appears in `test_installer_usb.py:216` as a non-QL device that the
installer must ignore. It is not a printing requirement.

Tusj accepts **any** identifier the library enumerates (`backend/printers.py:134`) and offers
the full list in the settings UI (`main.py:104-106`, `PrinterEditor.svelte:190`). So
installations may have stored identifiers that are not listed above. The full set offered to
users is inventoried in §3.5.

### 3.3 Media identifiers referenced by Tusj

| Identifier | Form (as Tusj uses it) | Where Tusj references it |
|---|---|---|
| `62` | endless | default everywhere: `config.example.yaml:11`, `label.py:16`, `PrinterEditor.svelte:26`, example designs, many tests |
| `29` | endless | `test_printers.py:15`, `test_designs.py`, `test_inventree.py` |
| `12` | endless | `test_layout.py:72`, `test_printers.py:287` (too narrow for InvenTree labels) |
| `38`, `50`, `54`, `102` | endless | `test_layout.py:72` (render fits every endless width) |
| `62red` | endless, two-colour | `config.example.yaml:11`, `test_printers.py:48`, `test_layout.py:40` |
| `62x29` | die-cut | `test_printers.py:50`, `test_layout.py:37,111` |

`63` appears in `test_printers.py:60` and `test_layout.py:45` as an identifier that must be
**rejected** (`unknown_media`).

Tusj's documentation promises "12–102 mm endless tape" (`README.md:18`, `ROADMAP.md:16`) and
die-cut labels through the label editor (`README.md:104`). Identifier format: media identifiers
are **strings** (YAML stores them quoted). They have a width form (`62`), a width×length form
(`62x29`) and a colour suffix (`62red`). Tusj compares them by exact, case-sensitive string
equality (`backend/builtin_plugins/designs.py:23-24`, `design.py:351`). The full set offered to
users is inventoried in §3.5.

### 3.4 Connection identifiers

| Form | Accepted pattern in Tusj | Source |
|---|---|---|
| `tcp://host` | IPv4 address or RFC 1123 hostname; port defaults to 9100 | `backend/printers.py:37,104-117,137-138` |
| `tcp://host:port` | port 1–65535 | same |
| `usb://0xVVVV:0xPPPP` | exactly 4 hex digits each, `0x` prefix required | `backend/printers.py:40` |
| `usb://0xVVVV:0xPPPP/SERIAL` | serial matches `[\w.-]+` | same; example `usb://0x04f9:0x209d/000F1Z401370` in `test_printers.py:78` |
| `file:///dev/usb/lpN` | only `/dev/usb/lp<digits>` | `backend/printers.py:41` |

Rejected by Tusj (`test_printers.py:57-68`): bare host, `http://`, invalid IPv4, port out of
range, a path after the host, USB IDs without `0x`, and any other `file://` path. IPv6 is not
accepted. Tusj stores the connection string verbatim and gives it unchanged to the library as
the printer identifier (`backend/printers.py:223`).

### 3.5 Identifiers offered to Tusj users (black-box inventory)

Tusj v0.4.0 offers every model and media identifier that `brother-ql-next` enumerates, with
no filtering (`backend/printers.py:147-164`, `main.py:104-106`, `PrinterEditor.svelte:31,190`).
Any of them can therefore be stored in an existing `config.yaml` or in a label-editor design.

**Procedure (D-Q01).** On 2026-12-04, an isolated virtual environment outside both
repositories was created with Python 3.12, `brother-ql-next==0.12.0` and `Pillow==10.4.0`
(Tusj's pins, `backend/requirements.txt`). A temporary script called only the public calls Tusj
makes, `ModelsManager().iter_elements()` and `LabelsManager().iter_elements()`, and printed
each element's `identifier` attribute. Nothing else was read from the elements. The package's
source files were not opened. The script was not committed.

**Models (19), in enumeration order:**

`QL-500`, `QL-550`, `QL-560`, `QL-570`, `QL-580N`, `QL-600`, `QL-650TD`, `QL-700`, `QL-710W`,
`QL-720NW`, `QL-800`, `QL-810W`, `QL-820NWB`, `QL-1050`, `QL-1060N`, `QL-1100`, `QL-1100NWB`,
`QL-1110NWB`, `QL-1115NWB`

**Media (28), in enumeration order:**

`12`, `18`, `29`, `38`, `50`, `54`, `62`, `62red`, `102`, `103`, `17x54`, `17x87`, `23x23`,
`29x42`, `29x90`, `39x90`, `39x48`, `52x29`, `54x29`, `60x86`, `62x29`, `62x100`, `102x51`,
`102x152`, `103x164`, `d12`, `d24`, `d58`

These are identifier **names** only: interface conventions, kept under provenance decision 1.
This inventory says nothing about which model can print which media, or about any dimension,
form factor or colour. Those facts are established from Brother documentation in #4, and each
identifier gets a supported, unsupported or unknown disposition there (TC-ID-07).

All 47 identifiers are compatibility targets (D-IDS). Manufacturer documentation decides which
model and media combinations and capabilities are actually supported.

The inventory contained `QL-1100NWB` and `QL-1115NWB`, which were not on the candidate list in
AGENTS.md §13 at the time. Under D-IDS they were added to it, as candidates only. The inventory
does not list the series names (for example "QL-1100/1110NWB") as single
identifiers. The media include a `d`-prefixed form (`d12`, `d24`, `d58`) besides the three
forms in §3.3.

## 4. Print operations Tusj performs

| Operation | Tusj behaviour | Source |
|---|---|---|
| Encode | Model, media, rotation `"0"`, threshold `70`, no dithering, compression on, cut on | `backend/printers.py:217-221` |
| Warnings | The library is set to raise on warnings (`exception_on_warning = True`) | `backend/printers.py:218` |
| Copies | `[image] * copies` in **one job**, with a cut after each copy | `backend/printers.py:219-221`, `ROADMAP.md:21` |
| Copy limit | 1–50, enforced by Tusj before rendering | `backend/main.py:31,260-261` |
| Send | Blocking send; the backend is selected from the URI scheme (`tcp`→network, `usb`→PyUSB, `file`→Linux kernel device) | `backend/printers.py:193-200,222-224`, `test_printers.py:299-303` |
| Outcome | Library result `did_print` → `printed`, otherwise `sent`; result `error` → `printer_error` with the library's error strings | `backend/printers.py:230-235` |
| Transport failure | Any exception from `send` → `printer_unreachable` (HTTP 502) | `backend/printers.py:212-214,225-228` |
| Connection test | TCP connect (3 s timeout), file exists, or USB `find(vendor, product)`; the serial is ignored | `backend/printers.py:237-260` |
| Concurrency | One lock per printer ID; different printers print and are tested in parallel threads | `backend/printers.py:281-303`, `test_printers.py:336-354`, `test_jobs.py:272` |

## 5. Image preparation and preview geometry

### 5.1 What Tusj hands to the printer

- **Mode:** `RGB` Pillow images, black content on white (`layout.py:199-201`,
  `design.py:357`). Text is drawn with Pillow's default anti-aliasing, so images contain grey
  pixels. The threshold decides how those print. Emoji and icons are already reduced to pure
  black and white by Tusj, because "the printers threshold the image" (`symbols.py:9-10,126-131`).
- **Width:** always exactly the media's *printable width in dots* (`Media.width_px`), across the
  tape (`label.py`, `layout.py`, `design.py:354`, bundled plugins).
- **Height:**
  - Endless: content height, cropped to what was drawn, up to a 4000 px scratch canvas for
    templates (`layout.py:199`), or `length_mm` × 300/25.4 for designs (`design.py:355`). Design
    `length_mm` may be 5–1000 mm (`design.py:223`).
  - Die-cut: exactly the media's *printable height in dots* (`design.py:355`).
- **Orientation:** Tusj rotates landscape designs itself (`ROTATE_270`, `design.py:372-374`) and
  passes rotation `"0"`. The image Tusj supplies is already in feed orientation.
- **Minimum length padding:** for endless media only, Tusj pads images shorter than the model's
  minimum print length with white, centring the content vertically. The padded image is used for
  both the preview and the print (`backend/printers.py:202-210`, `main.py:237`,
  `test_printers.py:320-333`). The file printer does not pad. Under D-Q16 this responsibility
  moves to Prent (TC-IM-05, TC-IM-08, TC-IM-10).
- **Two colours:** no image ever carries red. Tusj never asks for red printing, even on `62red`.
  Black/red printing is future work in Tusj (`ROADMAP.md:72`).

### 5.2 Media properties Tusj reads

`backend/media.py:13-59` defines the media facts Tusj depends on:

| Property | Meaning | Consumers |
|---|---|---|
| `id` | media identifier | config, designs, UI |
| `tape_mm` | physical tape width in mm | `MediaRequirements.accepts` (`plugin_api.py:138-141`), preview headers, UI |
| `width_px` | printable width in dots | every renderer, `Scale` (`layout.py:14`) |
| `height_px` | printable height in dots for die-cut; none for endless | die-cut designs, preview |
| `feed_px` | blank feed before and after an endless label, in dots; 0 for die-cut | preview headers |
| `two_color` | black/red media | UI (`PrinterEditor.svelte:35`), editor media list |
| `endless` | endless vs die-cut | validation, UI, rendering |
| length (mm) | die-cut label length | `media_options` (`printers.py:158`), editor (`design.py:262`) |

Tusj fixes the resolution at **300 dpi** (`backend/media.py:8-9`) for every model and media,
and converts dots to mm with `dots × 25.4 / 300`.

### 5.3 Preview geometry contract

`POST /preview/{label_type}` returns the prepared PNG plus these headers, computed by
`Media.dimensions` (`backend/media.py:46-59`, `main.py:240-246`) and read by the frontend
(`frontend/src/api.js:93-94`, `LabelPreview.svelte`):

| Header | Endless | Die-cut |
|---|---|---|
| `X-Label-Tape-Mm` | tape width | tape width |
| `X-Label-Printable-Mm` | printable width | printable width |
| `X-Label-Length-Mm` | image height + 2 × feed | label length (from printable height) |
| `X-Label-Feed-Mm` | feed | (label length − image height) / 2 |

All values are rounded to 0.1 mm. The preview image and the printed image must be identical:
`test_printers.py:213-214` compares the bytes for the file printer. The README promises "a
preview drawn by the backend exactly as it prints" (`ROADMAP.md:25`).

### 5.4 Regression observations from Tusj's tests

These assertions in Tusj's own tests will run against Prent-backed media data after
migration. They are recorded **only** so that issue #4 can compare them with manufacturer
documentation. See §1.3.

| Tusj assertion | Location |
|---|---|
| `62`: tape 62 mm, printable width 696 dots, feed 35 dots, endless, printable 58.9 mm | `test_layout.py:32-34` |
| `62` with a 236-dot image: length 25.9 mm, feed 3.0 mm | `test_layout.py:50-51` |
| `62x29`: die-cut, printable height 271 dots, feed 0 | `test_layout.py:37-38` |
| `29`: printable width 306 dots (via `Scale(306)` comment) | `test_layout.py:57` |
| `62red`: two-colour | `test_layout.py:40`, `test_printers.py:48` |
| `62`, `29`: `tape_mm` serialised as integers `62`, `29` | `test_printers.py:30,46,89` |
| Minimum endless print length: `QL-820NWB` 150 dots, `QL-500` 295 dots | `test_printers.py:320` |
| Layout reference width 696 dots ("62 mm tape at 300 dpi") | `layout.py:3,14` |

Issue #4 compared these with Brother's references
([protocols/brother/findings.md §4](protocols/brother/findings.md#4-tusj-regression-observations-compared)).
No numeric conflict was found. The `62red` two-colour property cannot be confirmed, because no
reference documents two-colour media. The 35-dot feed is the documented *minimum* of a
configurable margin, not a fixed media property.

### 5.5 Threshold behaviour today (black-box observations)

**Procedure (D-Q05).** The environment from §3.5 was used. A temporary script built synthetic
Pillow images 696 dots wide (the width Tusj supplies for `62`) and passed them to the public
`convert()` call with Tusj's arguments: label `62`, rotation `"0"`, no dithering, compression
on, cut on, `exception_on_warning = True`. The default model was `QL-820NWB`. The only
operation applied to the output was a byte-for-byte **equality** comparison between two
inputs. For example: "does a uniform grey image of level *g* produce the same output as a
uniform black image?" Output was never decoded, interpreted, stored or committed.

Luminance *L* below means the value Pillow's documented `convert("L")` produces: ITU-R 601-2
luma, *L* = R × 299/1000 + G × 587/1000 + B × 114/1000, as an integer from 0 to 255.

| Observation | Result |
|---|---|
| Uniform grey at `threshold=70` | Levels 0–179 print black, 180–255 white. Monotonic. No outcome other than all-black or all-white |
| Same cut-off for `QL-700`, `QL-500`, `QL-1060N` | Yes: 180 is the first white level on every model tested |
| Grey `L` image against an equal `RGB` grey | Identical output |
| Colour images (406: 400 random colours, plus yellow, cyan, magenta and 3 pastels) | All 406 follow "black if *L* < 180". "Mean of R, G, B < 180" matched 364, "max channel < 180" matched 214 |
| Equivalence with the rule "black if *L* < *c*" on mixed images (a 0–255 horizontal gradient, and anti-aliased text at 12, 24, 40 and 96 px) | Identical output for exactly *c* = 180, and for no other *c* |
| Transparency (RGBA black over nothing) | Alpha 0 → white. Alpha 75 or below → white, 76 or above → black. This matches compositing against white and then applying *L* < 180 (255 − 75 = 180, 255 − 76 = 179) |
| Pure black-and-white input | Output identical for `threshold` 1, 10, 50, 70, 90 and 99 |
| First white grey level for other `threshold` values | 0 → 1, 1 → 4, 10 → 27, 25 → 65, 50 → 129, 60 → 154, 75 → 193, 80 → 205, 90 → 231, 99 → 254. At 100, black and white input gave identical output |
| Compression off | Same classification as compression on (checked at level 77) |

**Consequences for Prent (requirements TC-IM-04, TC-IM-11, TC-IM-12):**

- Tusj's current behaviour is "black if *L* < 180", with *L* as defined above. With Prent's rule
  "black if *L*/255 < τ", the **Tusj-compatible threshold is exactly τ = 180/255** (D-T180):
  *L* ≤ 179 is black and *L* ≥ 180 is white. **τ = 0.7 is not equivalent**: it prints
  *L* = 179 white, one grey level lighter than today.
- τ = 180/255 is an explicit compatibility setting that Tusj passes to Prent. It is not
  necessarily Prent's universal default.
- Prent obtains *L* with Pillow's documented `"L"` mode conversion (D-Q17). Tests must pin the
  boundary: *L* = 179 is black and *L* = 180 is white at τ = 180/255. Floating-point rounding in
  the comparison must not move this boundary.
- Transparent input is composited against white, which agrees with D-Q05.
- The table of other `threshold` values is informational. Tusj uses only 70.

## 6. Status reporting and error semantics

### 6.1 Outcomes Tusj records and shows

| Tusj status | Meaning | Produced by | Source |
|---|---|---|---|
| `sent` | data sent, no printer confirmation | Brother driver when the library reports no `did_print` | `printers.py:235` |
| `printed` | printer confirmed | Brother driver when `did_print` is true | `printers.py:235`, `test_jobs.py:178-184` |
| `saved` | PNG written | file printer | `printers.py:274` |
| `pending` | recorded before submission | `jobs.begin` | `jobs.py:59-67` |
| `interrupted` | outcome unknown (crash, unexpected exception) | startup recovery, `do_print` | `jobs.py:56`, `main.py:268-275` |

The UI asks the user to confirm before reprinting an `interrupted` job ("This job may already
have printed", `locales/en.js:112`, `JobLog.svelte:40`). Tusj never retries automatically
(`main.py:249-256`, `test_jobs.py:165-176,223`).

### 6.2 Error codes Tusj exposes that depend on the printer library

| Tusj code | HTTP | Trigger today | Source |
|---|---|---|---|
| `unknown_model` | 400 | model not in the library's model list | `printers.py:134-135` |
| `unknown_media` | 400 | media not in the library's label list | `media.py:33-35` |
| `media_not_supported` | 400 | label type does not accept the media (width, endless/die-cut, exact design media) | `main.py:233-235`, `label.py:95-97`, `design.py:351-353` |
| `printer_unreachable` | 502 | connection test failed, **or any exception from `send`** | `printers.py:212-214,225-228,237-256` |
| `usb_unavailable` | 502 | PyUSB/libusb missing or failing during the connection test | `printers.py:257-260`, `test_printers.py:140-152` |
| `printer_error` | 502 | the library returned outcome `error`; parameter `errors` = comma-joined status messages | `printers.py:231-234`, `test_printers.py:306-317` |
| `print_outcome_unknown` | 500 | any non-`AppError` exception during print, including exceptions **from encoding before anything was sent** | `main.py:268-275` |

Network printers always report `sent` in Tusj. The README tells users that an empty roll or an
open cover is not detected over the network (`README.md:131`, `ROADMAP.md:90`). Over USB, the
library's status read is what produces `printed` or `printer_error`. When Tusj reports
*printed* over USB, and how it reports errors, has not yet been verified on hardware
(`ROADMAP.md:43`).

## 7. Compatibility requirements

**M** = mandatory for replacing `brother-ql-next` in Tusj v0.4.0 without regressions, or
required by a maintainer decision (§1.4). **O** = optional improvement; it makes the migration
safer or simpler, but Tusj can ship without it. Under MG-07, reproducing an existing defect is
never a requirement. **#4** = the requirement depends on a specification still to be established from
manufacturer documentation in issue #4 (see §9). Requirement IDs are stable: do not renumber
them; add new IDs at the end of a section.

### 7.1 Identifiers (ID)

| ID | P | Requirement | Trace | Verify by |
|---|---|---|---|---|
| TC-ID-01 | M | Accept Brother model identifiers in Tusj's existing spelling (`QL-820NWB`, `QL-700`, `QL-500`), compared exactly and case-sensitively. | §3.2 | unit |
| TC-ID-02 | M | Support at least `QL-700` (USB) and `QL-820NWB` (network) for printing. | tusj#14 acceptance criteria | protocol + hardware |
| TC-ID-03 | M | Accept media identifiers in Tusj's existing string forms: width (`62`), width×length (`62x29`) and colour suffix (`62red`), compared exactly. | §3.3 | unit |
| TC-ID-04 | M | Support at least the media referenced by Tusj: endless `12`, `29`, `38`, `50`, `54`, `62`, `102`; two-colour `62red`; die-cut `62x29`. Each one must map to documented specifications. Support on a given model is decided per model. | §3.3, `README.md:18` | unit + protocol, #4 |
| TC-ID-05 | M | Reject unknown model and media identifiers with distinct, catchable errors (Tusj maps them to `unknown_model` and `unknown_media`). | `test_printers.py:60-61` | unit |
| TC-ID-06 | M | Enumerate supported models and supported media in a deterministic order, so that Tusj can build `GET /printers/options` without the GPL library. | `main.py:104-106` | unit |
| TC-ID-07 | M | Give every identifier in the §3.5 inventory (19 models, 28 media) an explicit disposition, backed by #4: supported, unsupported or unknown, and for media, per model. A stored configuration whose model and media combination is printable according to manufacturer documentation must keep working with the same identifiers (MG-01). Never report an identifier as supported only because it is a known name. | §3.5, D-Q01, D-IDS, MG-01, AGENTS.md §9 | unit + docs, #4 |
| TC-ID-08 | O | Expose a way to tell whether a media identifier is *known but not supported on this model*, separately from *unknown*, so that Tusj can explain an incompatible stored configuration. | §8 R-03 | unit |

### 7.2 Connections and transports (CN)

| ID | P | Requirement | Trace | Verify by |
|---|---|---|---|---|
| TC-CN-01 | M | Parse `tcp://host` and `tcp://host:port`, with a default port of 9100, for IPv4 addresses and hostnames. | §3.4 | unit |
| TC-CN-02 | M | Parse `usb://0xVVVV:0xPPPP` and `usb://0xVVVV:0xPPPP/SERIAL` (serial `[\w.-]+`). | §3.4, `test_printers.py:77-83` | unit |
| TC-CN-03 | M | Parse `file:///dev/usb/lpN` and write to the Linux printer device. | §3.4 | unit + transport |
| TC-CN-04 | M | Accept the same string Tusj stores, without reformatting, so that existing `config.yaml` files keep working. Prent may accept more forms than Tusj. Anything Tusj accepts today must still parse, including `tcp://host:` (default port, D11-PORT), with the approved exceptions in D11-STRICT: non-ASCII digits in a TCP port or in `lpN`, and host name labels longer than 63 characters, are rejected. | `printers.py:223`, tusj#14, D11-PORT, D11-STRICT | unit |
| TC-CN-05 | M | When several devices match a USB vendor/product, select by serial if one is given. If none is given and several match, fail clearly instead of picking one arbitrarily. | tusj#14 ("USB (including serial selection)") | transport (mock) |
| TC-CN-06 | M | TCP raw-port printing for network models. | tusj#14 | transport (local server) + hardware |
| TC-CN-07 | M | USB printing through PyUSB as an optional dependency; importing Prent must not require PyUSB or libusb. | `printers.py:251-252`, AGENTS.md §16 | unit + transport |
| TC-CN-08 | M | Explicit, documented timeouts for connect and for send. Tusj sets none for sending today, so Prent's defaults must suit a blocking web request. | `printers.py:222-224`, AGENTS.md §20 | transport |
| TC-CN-09 | M | Never reconnect and resend after transmission may have started. | MG-06, tusj#14, AGENTS.md §8 | transport |
| TC-CN-10 | M | Usable from several threads at once for **different** printers, with no shared mutable global state. Serialisation for the same printer stays in Tusj. | `printers.py:281-303` | unit (threads) |
| TC-CN-11 | O | Connection test per transport: TCP connect, device-file presence or access, USB device found (honouring the serial). Then Tusj does not need to import `usb.core` itself. | `printers.py:237-260` | unit + transport |
| TC-CN-12 | O | When USB is unavailable (PyUSB not installed, no libusb backend), say so with an error distinct from "device not found", so that Tusj can keep `usb_unavailable` distinct from `printer_unreachable`. | `test_printers.py:140-152` | unit |
| TC-CN-13 | O | Report a QL that is visible on USB but has no printer-class interface (for example Editor Lite mode) with an actionable error. | `docs/usb-printers.md`, `scripts/raspberry-pi/usb.sh:29-31,54-63`, AGENTS.md §13 | transport + hardware, #4 |
| TC-CN-14 | M | TCP port 9100 is the default port for `tcp://host`, configurable per connection. It is documented as a compatibility default, not a Brother specification (D4-9100). | §3.4, D4-9100 | unit |

### 7.3 Media model and geometry (MD)

| ID | P | Requirement | Trace | Verify by |
|---|---|---|---|---|
| TC-MD-01 | M | Expose for each media: identifier, physical tape width (mm), endless or die-cut, die-cut label length (mm), printable width (dots), printable height for die-cut (dots), and two-colour capability. | §5.2 | unit |
| TC-MD-02 | M | Expose the blank feed before and after an endless label (or the documented equivalent), so that Tusj can keep computing the `X-Label-Length-Mm` and `X-Label-Feed-Mm` preview headers. | §5.3 | unit, #4 |
| TC-MD-03 | M | Expose the model's resolution, so that Tusj can convert dots to mm. State whether printable dimensions depend on the model as well as on the media. | `media.py:8-9`, AGENTS.md §10 | unit, #4 |
| TC-MD-04 | M | Expose the model's minimum and maximum print length in dots. | `printers.py:205`, `test_printers.py:320` | unit, #4 |
| TC-MD-05 | M | Dot dimensions come from manufacturer documentation, with documented rounding. Record any difference from the Tusj regression observations (§5.4) as a migration item before Tusj switches over. | §1.3, §5.4 | docs + unit, #4 |
| TC-MD-06 | M | Validate the media against the model, with a clear error for a combination the model cannot print. | MG-02, AGENTS.md §10, §8 R-03 | unit, #4 |
| TC-MD-07 | M | Do not change physical print geometry silently. Before Tusj migrates, list in this document or the migration notes every model and media pair where Prent's documented geometry (printable width, length, feed, alignment, resolution) would change the physical output compared with today, and get maintainer approval for each one. | MG-03, MG-08, §5.4 | docs + hardware comparison, #4 |

### 7.4 Image preparation (IM)

| ID | P | Requirement | Trace | Verify by |
|---|---|---|---|---|
| TC-IM-01 | M | Accept `RGB` Pillow images (also `L` and `1`) whose width equals the media's printable width in dots, with the image width across the tape. | §5.1 | unit |
| TC-IM-02 | M | Do not rotate by default. Tusj supplies images already in feed orientation and relies on rotation "0". | `printers.py:220`, `design.py:372-374` | unit |
| TC-IM-03 | M | Never crop, scale or stretch silently. Reject images whose width does not match, die-cut images whose height does not match the label's printable height, and endless images longer than the model's maximum length, with an image-validation error. | AGENTS.md §12, §5.1 | unit |
| TC-IM-04 | M | Monochrome conversion takes a normalised luminance threshold τ in [0.0, 1.0]. Luminance *L* is the integer greyscale intensity (0–255) from Pillow's documented `"L"` mode conversion. A pixel becomes black when *L*/255 < τ, otherwise white. No dithering unless requested. The parameter, the luminance definition and the comparison are documented. | D-Q05, D-Q17, `printers.py:220` | unit |
| TC-IM-05 | M | Prent owns minimum-length padding. Endless images shorter than the model's documented minimum length are padded with white to that minimum, content centred along the feed direction, as Tusj does today: `top = missing // 2`, `bottom = missing - top`, so an odd extra row goes at the bottom. Images already at the minimum (for example padded by Tusj) are not changed. Then Tusj can drop its own padding. Whether padding is automatic or an explicit option is an API decision, but it is never silent: the prepared image shows it. *(Issue #21: padding is automatic, with no option; `PreparedImage` reports the top and bottom rows.)* | D-Q16, D21-GEO, `printers.py:202-210`, `test_printers.py:320-333` | unit, #4 |
| TC-IM-06 | M | Preparation is deterministic, and the transform used for the preview is the same one used for the print. | D-Q16, `test_printers.py:213-214`, AGENTS.md §12 | unit |
| TC-IM-07 | M | Printing black-only content on two-colour media (`62red`) works on the models that accept that media, or is rejected clearly. Never print it wrongly or silently. | §5.1, Q-04 | protocol + hardware, #4 |
| TC-IM-08 | M | Offer a public "prepare for print" step that returns the exact image to be printed (after padding, alignment and thresholding), so that Tusj's preview uses the same preparation logic as the print. | D-Q16, AGENTS.md §12, `ROADMAP.md:25` | unit |
| TC-IM-09 | O | Black/red two-colour printing. Tusj does not use it in v0.4.0. | `ROADMAP.md:72` | — (future) |
| TC-IM-10 | M | The API prevents unintended double transformation. Printing an image that came out of "prepare for print" must not pad, align, threshold or otherwise transform it a second time. Unprepared and prepared input are distinguishable, or preparation is idempotent and tested as such. | D-Q16 | unit |
| TC-IM-11 | M | Images with transparency are composited against white before luminance is computed. | D-Q05, §5.5 | unit |
| TC-IM-12 | M | The Tusj-compatible threshold τ = 180/255 reproduces Tusj's current output exactly: black if *L* < 180, so *L* = 179 is black and *L* = 180 is white. This holds on synthetic grey, gradient, anti-aliased text and colour inputs. It is documented as an explicit compatibility setting, not as Prent's universal default. τ = 0.7 is documented as **not** equivalent. Prent's regression tests use Prent-generated synthetic images and Prent-derived expected results, never `brother-ql-next` output. | D-Q05, D-Q17, D-T180, §5.5 | unit |
| TC-IM-13 | M | Prent owns printer-specific alignment: placing the printable-width image on the model's print head (offsets and margins) as documented by the manufacturer. Callers supply only the printable-width image. | D-Q16, §5.1 | unit + protocol, #4 |

### 7.5 Print jobs (PJ)

| ID | P | Requirement | Trace | Verify by |
|---|---|---|---|---|
| TC-PJ-01 | M | Print `copies` ≥ 1 identical labels as **one** submission, so that a failure cannot leave a half-retried job. | `printers.py:219-221` | protocol + integration |
| TC-PJ-02 | M | Automatic cut after each copy on endless media, and after each label on die-cut media, on models that have a cutter. | `printers.py:221`, `ROADMAP.md:21` | protocol + hardware, #4 |
| TC-PJ-03 | M | Reject a cut option on a model without a cutter instead of ignoring it silently. Tusj always asks for a cut today. | AGENTS.md §11, Q-06 | unit, #4 |
| TC-PJ-04 | M | Use compression where the model supports it. Tusj always asks for it, so on models without compression Prent must define, document and test what happens (encode uncompressed if the option means "prefer", or reject if it means "require"). | `printers.py:221`, Q-07 | unit + protocol, #4 |
| TC-PJ-05 | M | Raster encoding comes only from Brother documentation and is checked with byte-level protocol fixtures. | tusj#14, AGENTS.md §13 | protocol |
| TC-PJ-06 | M | Print endless and die-cut media. | tusj#14, `README.md:104` | protocol + hardware |
| TC-PJ-07 | O | No-cut and cut-at-end options for future Tusj features. Not used by v0.4.0. | AGENTS.md §11 | unit |
| TC-PJ-08 | M | The compression option has three values: *disabled*, *preferred* and *required*. *Preferred* falls back to uncompressed encoding where the model's compression support is unsupported, conflicting or unknown. *Required* is rejected before submission there. Tusj uses *preferred*. | D4-CMP, Q-19, R-17 | unit + protocol |

### 7.6 Outcomes, status and errors (ST)

| ID | P | Requirement | Trace | Verify by |
|---|---|---|---|---|
| TC-ST-01 | M | Outcome `sent` when transmission completed and the printer gave no confirmation. This is always the case over TCP unless network status is documented and verified (Q-08). | `printers.py:230-235`, `README.md:131` | transport + integration |
| TC-ST-02 | M | Outcome `printed` only on printer evidence. Tusj persists it as a verified physical status. | MG-05, `test_jobs.py:178-184`, AGENTS.md §11 | protocol (status fixtures) + hardware |
| TC-ST-03 | M | A printer-reported error (no media, cover open, wrong media, cutter jam and similar) gives a printer error that carries human-readable descriptions (Tusj shows them through `{errors}`) and stable, machine-readable conditions. | `printers.py:231-234`, `test_printers.py:306-317` | unit (status decoding) + hardware, #4 |
| TC-ST-04 | M | Printer errors are distinguishable from transport errors. Connection failures before any byte was sent are distinguishable from failures after transmission began. The second case gives an `unknown` outcome, not "unreachable", and is never retransmitted automatically. | MG-04, MG-06, `printers.py:225-228`, §8 R-05 | transport (mock) |
| TC-ST-05 | M | Validation, preparation and encoding errors are raised **before** any byte is sent, as distinct exceptions. Then Tusj can report "not printed" instead of `print_outcome_unknown`. | MG-04, `main.py:268-275`, §8 R-06 | unit |
| TC-ST-06 | M | Status decoding for USB on the hardware targets (QL-700 at minimum). | tusj#14, `ROADMAP.md:43` | protocol + hardware, #4 |
| TC-ST-07 | M | Every Prent exception derives from a single base (`PrentError`), so that Tusj can map any library failure to an `AppError` without a blind `except Exception`. Underlying exceptions are chained. | `printers.py:227`, AGENTS.md §15 | unit |
| TC-ST-08 | M | State, per transport and per model, whether status is available. Tusj uses this to explain "sent" to users. | `README.md:131`, AGENTS.md §8 | unit + docs |
| TC-ST-09 | O | Linux device-file (`/dev/usb/lp*`) status reading, if documented and verified. Otherwise report `sent`. | §4, Q-09 | transport + hardware |
| TC-ST-10 | O | A read-only status query (no print) that Tusj could use for `GET /printers/status` instead of a plain TCP connect. | `main.py:413-416` | transport + hardware |

### 7.7 Packaging and integration (PK)

| ID | P | Requirement | Trace | Verify by |
|---|---|---|---|---|
| TC-PK-01 | M | Prent installs from PyPI (or a pinned artefact) on Python 3.11+ and on Linux amd64 and arm64 in Tusj's container images. Runtime dependencies are limited to Pillow, with PyUSB as an extra. | tusj#14, `backend/requirements.txt` | build + clean install |
| TC-PK-02 | M | Prent does not depend on `brother-ql`, `brother-ql-next` or any other GPL package, directly or indirectly. | tusj#14 | dependency audit |
| TC-PK-03 | M | Pillow compatibility covers Tusj's pin (`Pillow==10.4.0`), or the required minimum is documented before Tusj upgrades. | `backend/requirements.txt` | CI matrix or documented floor |
| TC-PK-04 | M | MIT licence and third-party notices ship in the sdist and the wheel, so that Tusj can package them. | tusj#14 | build inspection |
| TC-PK-05 | M | Importing Prent needs no hardware, privileges or USB drivers, so that Tusj's test suite and containers without USB work. | AGENTS.md §4 | unit |
| TC-PK-06 | O | A mock transport and a documented test pattern, so that Tusj can replace its `monkeypatch(printers, "send", ...)` fixtures with Prent's public test helpers. | `conftest.py:35-47` | unit |

## 8. Known Tusj limitations and migration risks

Under MG-07, the existing defects below (R-05, R-06, R-07, R-09 and R-12) are recorded so that
the migration fixes or avoids them. They are **not** behaviour Prent must reproduce.

| ID | Risk or limitation | Consequence | Mitigation |
|---|---|---|---|
| R-01 | Tusj lets users choose any of the 19 models and 28 media the GPL library enumerates, in any combination (§3.5). | Installations may store identifiers or combinations that Prent does not support at first, or that are not printable according to Brother documentation. Upgrading must not lose configuration (tusj#14). | TC-ID-07, TC-MD-06. Tusj keeps unsupported stored entries and reports an actionable error when they are used, not when the config loads. |
| R-02 | Media geometry in Tusj today comes from the GPL library's data. Prent's documented values may differ. | Preview size, font scaling (`Scale`) and design positions shift. Tusj's own test assertions (§5.4) fail. | TC-MD-05. Compare in #4, record the differences, and update the Tusj tests as part of the deliberate migration. |
| R-03 | Tusj never checks media against model (any `model` + `media` pair is accepted). | Prent's model-specific validation can reject a configuration that is stored today. | TC-MD-06, TC-ID-08. Tusj shows the error at test or print time. |
| R-04 | Tusj fixes 300 dpi for every model and media (`media.py:8`). | Wrong mm in the preview if a target model or mode is not 300 dpi. | TC-MD-03. Tusj takes the resolution from Prent. |
| R-05 | Every exception from `send` becomes `printer_unreachable`, even after data may have been sent. | "Unreachable" may be shown for a job that printed. Users may reprint and get duplicates. | TC-ST-04. Tusj maps an ambiguous transmission to `print_outcome_unknown` / `interrupted`. |
| R-06 | Encoding happens outside the `try` in `BrotherQLDriver.print`, and `exception_on_warning` turns library warnings into exceptions. A preparation failure becomes `print_outcome_unknown` and is recorded as `interrupted`. | A job that certainly did **not** print is labelled "may already have printed". | TC-ST-05. Validation errors before submission. |
| R-07 | The USB connection test ignores the serial, and the print path relies on the library's device selection. | With two identical QLs, the test may pass for the wrong unit. Printing may target the wrong unit. | TC-CN-05, TC-CN-11. |
| R-08 | Tusj's `threshold=70` has its own, undocumented semantics. Measured as a black box, it means "black if *L* < 180" (§5.5). | A naive mapping to τ = 0.7 prints luminance 179 white, so grey edges of anti-aliased text print slightly lighter. | TC-IM-04, TC-IM-12. Tusj passes τ = 180/255 (D-T180). |
| R-09 | Tusj does not check maximum length (designs up to 1000 mm, template canvas up to 4000 px). | Prent rejects labels over the model maximum that Tusj does not prevent today. The library's behaviour for such labels is unknown. | TC-IM-03, TC-MD-04. Tusj validates design length against the model maximum. |
| R-10 | `62red` is offered and selectable, but Tusj never prints red. | Behaviour of black-only rasters on two-colour media is unverified, and may differ by model. | TC-IM-07, Q-04. |
| R-11 | Tusj always asks for compression and cutting, whatever the model. | Models without a cutter or without compression may behave differently from today, which is unverified. | TC-PJ-03, TC-PJ-04, Q-06, Q-07. |
| R-12 | Network discovery chooses the model by substring match of the SNMP description against the model list (`PrinterEditor.svelte:104`). | This already goes wrong today: `QL-1100` is enumerated before `QL-1100NWB` (§3.5) and is a substring of it, so a discovered "Brother QL-1100NWB" is matched as `QL-1100`. Order changes in Prent could move the problem elsewhere. | TC-ID-01, TC-ID-06. Keep exact spellings and a deterministic order. Tusj should prefer the longest match (Tusj-side fix). |
| R-13 | USB status, the conditions for *printed*, and error reporting have not been verified on hardware (`ROADMAP.md:43`). The Linux device backend has no Tusj tests that cover status. | Before migration there is no hardware baseline to compare Prent against. | Hardware verification in Prent (docs/hardware-verification.md). Record the baseline observations before migration if possible. |
| R-14 | Some installed Tusj configs use the legacy single `printer:` section (defaults `QL-820NWB`, `62`, `tcp://<ip>`). | None for Prent: Tusj migrates it into the same identifiers. | Covered by TC-ID-01, TC-ID-03 and TC-CN-01. The migration stays in Tusj. |
| R-15 | Print history stores the library's error strings as opaque text (`jobs.py`). | Old entries keep the old wording. New entries use Prent's wording. | No data migration needed. Tusj must not parse the strings. |
| R-16 | Copies are encoded as N pages in one job. Whether Prent uses N pages or a native copy count is not observable to Tusj, except for the cut behaviour and for partial failures. | A partial failure mid-job is ambiguous either way. | TC-PJ-01, TC-ST-04. Report `unknown`, and never resend. |
| R-17 | Brother documents **no compression on QL-700** (nor on QL-500/550/560, QL-600 or QL-800), while Tusj always asks for it. *(Added by #4.)* | If compression is treated as required, Tusj's QL-700 USB printing breaks. | TC-PJ-04, TC-PJ-08; resolved by D4-CMP (*preferred*). |
| R-18 | Brother's flow charts show "printing completed" being sent before a page has physically finished, and a later error forcing a reprint of that page. *(Added by #4.)* | A naive mapping of that status to `printed` would claim physical completion without evidence (MG-05). | TC-ST-02; D4-PRT, BR-HW06. |
| R-19 | `QL-700` + `102` is excluded by Brother. `QL-820NWB` + `102` and any model with `18`, `39x90` or `62red` (as media geometry) have no documented basis. *(Added by #4.)* | Stored configurations with these pairs would be rejected after migration. | TC-ID-07, TC-ID-08, TC-MD-06; Q-21. |
| R-20 | Brother's raster references do not give the raw TCP port (9100) or any network status channel. *(Added by #4.)* | Network support rests on an established convention, not on these documents. Network outcomes stay `sent`. | TC-CN-06, TC-CN-14, TC-ST-01; D4-9100, D4-SENT, BR-HW08. |
| R-21 | ~~Tusj centres short endless labels in the padded image; Prent padded at the bottom (D21-GEO, first version).~~ *(Added by #21.)* **Resolved (#21):** D21-GEO was amended and Prent centres the padding as Tusj does, odd extra row at the bottom; already-padded input is unchanged. | None remaining for placement. | TC-IM-05, TC-IM-08. Whether the minimum includes the feed stays BR-Q07. |

## 9. Open questions

Items marked **#4** are to be answered from manufacturer documentation in issue #4. Hardware
observations alone are not enough for them. Resolved questions keep their IDs and are struck
through.

| ID | Question | Resolve in | Blocks |
|---|---|---|---|
| Q-01 | ~~What is the full set of model and media identifiers a Tusj installation can have stored?~~ **Resolved** (D-Q01): black-box inventory in §3.5. | — | — |
| Q-02 | Per model: resolution(s), print-head width in dots, printable width per media, and left/right offsets or margins. Are printable dimensions per media only, or per model and media? | #4: **largely answered**, blocked by BR-C01/C02/C03 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-MD-01, TC-MD-03, TC-IM-01 |
| Q-03 | Per model: minimum and maximum print length, for endless and die-cut. | #4: **answered** ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-MD-04, TC-IM-03, TC-IM-05 |
| Q-04 | Two-colour media: which models accept `62red`-type media, and how must a black-only raster be sent on it (two-colour mode with an empty red plane, or a single-colour mode)? What happens on models without two-colour support? | #4: **partly answered**; open as BR-Q04 / BR-HW04 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-IM-07, TC-ID-04 |
| Q-05 | ~~Threshold semantics for Prent, and which value reproduces Tusj's current output.~~ **Resolved** (D-Q05): normalised τ, black below τ, alpha composited against white. The equivalent range is in §5.5. | — | — |
| Q-06 | Which candidate models have an automatic cutter, and how is "cut after each label" against "cut at end" encoded? | #4: **partly answered**; BR-Q10, BR-HW05 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-PJ-02, TC-PJ-03 |
| Q-07 | Which models support raster compression, and in which mode? | #4: **answered** per model; decision Q-19 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-PJ-04 |
| Q-08 | Do network QL models (for example QL-820NWB) give status over the raw TCP port or another documented channel? If not, `sent` stays the network outcome. | #4: **answered (no documented network status)**; port undocumented ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-ST-01, TC-ST-08 |
| Q-09 | Can status be read through the Linux `usblp` device file, and is it documented? | #4: **not documented**; hardware only, BR-HW09 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-ST-09 |
| Q-10 | Status packet layout, error bits and phase or notification values. Which of them is sufficient evidence for `printed`? | #4: **layout answered**; completion evidence → decision Q-20 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-ST-02, TC-ST-03, TC-ST-06 |
| Q-11 | USB vendor and product IDs per model, the printer-class interface and endpoint layout, and Editor Lite / mass-storage mode on QL-700 and the QL-800 series. Tusj's own docs name `04f9:2042` for the QL-700 and use `04f9:209d` as an example. Neither is a verified specification yet. | #4: **partly answered**; Editor Lite open, BR-HW07 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-CN-02, TC-CN-05, TC-CN-13 |
| Q-12 | The feed or margin before and after an endless label: the documented value per model and media, and whether it can be changed by command. | #4: **answered** ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-MD-02 |
| Q-13 | Die-cut media: documented label length, printable height, gap handling and any per-model differences for `62x29` and other die-cut media. | #4: **answered** ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-MD-01, TC-PJ-06 |
| Q-14 | Media identifier to Brother media specification (DK product code, width, length, colour) for every media in TC-ID-04, taken from Brother documentation. | #4: **partly answered**; DK codes absent; Q-21 ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-ID-04 |
| Q-15 | Initialisation, mode-switch, print-information, raster-line and print/feed command sequences for each target model, including the multi-page sequence used for copies. | #4: **answered** ([findings §5](protocols/brother/findings.md#5-tusj-open-questions-q-02q-15)) | TC-PJ-01, TC-PJ-05 |
| Q-16 | ~~Whether Prent should own minimum-length padding.~~ **Resolved** (D-Q16): Prent owns padding and alignment. Preview and print share the preparation logic. Double transformation is prevented. | — | — |
| Q-17 | ~~Luminance definition for τ.~~ **Resolved** (D-Q17, D-T180): Pillow's documented `"L"` mode conversion. The Tusj-compatible threshold is exactly 180/255. | — | — |
| Q-18 | What is `QL-1100NWB`? No Brother reference, USB product ID or status model code exists for it (BR-Q01). Its disposition is unknown, and it must not be mapped to QL-1100 or QL-1110NWB without evidence. *(Added by #4.)* | **Decided (D4-1100NWB):** stays unresolved, no alias | TC-ID-07, R-12 |
| Q-19 | Compression semantics: does a compression request mean *prefer* or *require*? Brother documents no compression on QL-700 (BR-Q09). *(Added by #4.)* | **Resolved (D4-CMP)** | TC-PJ-04, TC-PJ-08, R-17 |
| Q-20 | What evidence gives `printed`, given that "printing completed" can precede physical completion (BR-Q12)? *(Added by #4.)* | **Principle decided (D4-PRT)**; exact rule from BR-HW06 | TC-ST-02, TC-ST-04, R-18 |
| Q-21 | Disposition of identifiers and pairs without documentation (`18`, `39x90`, `62red`; undocumented model + media pairs), and confirmation of the identifier-to-media name correspondence (BR-Q02, BR-Q05). *(Added by #4.)* | **Partly resolved (#19):** the rule is D7-Q05; `18`, `39x90` and `62red` are known, undocumented and rejected as unknown combinations, with no alias (D19-Q02); all 28 media have dispositions for QL-700 and QL-820NWB; the name correspondence is approved for the seven initial media. Dispositions for the other models and correspondence for the other media remain open | TC-ID-07, TC-ID-08, R-19 |
| Q-22 | May values from Brother's references be used in Prent code and fixtures, given the documents' usage conditions (provenance PV-01 to PV-04)? *(Added by #4.)* | **Resolved (D4-PV)**: yes, for functional values | all #4-dependent implementation |

## 10. Traceability summary

| Area | Mandatory | Optional | Needs #4 | Count |
|---|---|---|---|---|
| Identifiers (TC-ID) | 01–07 | 08 | 04, 07 | 8 |
| Connections (TC-CN) | 01–10, 14 | 11–13 | 13 | 14 |
| Media and geometry (TC-MD) | 01–07 | — | 02–07 | 7 |
| Image preparation (TC-IM) | 01–08, 10–13 | 09 | 05, 07, 13 | 13 |
| Print jobs (TC-PJ) | 01–06, 08 | 07 | 02–04 | 8 |
| Status and errors (TC-ST) | 01–08 | 09–10 | 03, 06 | 10 |
| Packaging (TC-PK) | 01–05 | 06 | — | 6 |
| **Total** | **57** | **9** | | **66** |

Open questions: Q-01, Q-05, Q-16 and Q-17 are resolved. Issue #4 answered Q-03, Q-07, Q-08,
Q-12, Q-13 and Q-15 from manufacturer documentation, and answered Q-02, Q-04, Q-06, Q-10, Q-11
and Q-14 in part. Q-09 is not documented and is optional (D4-DEV). Of the questions issue #4
added, Q-19 and Q-22 are resolved, Q-18 and Q-20 have decided principles, and Q-21 stays open
for the Brother media registry; issue #19 resolved it in part for QL-700 and QL-820NWB. None of
the open items blocks the core SDK (§12).

Later Prent issues should name the requirement IDs they satisfy. Tests should name them in
their docstrings, for example `"""TC-CN-02: USB URI with serial."""`.

## 11. Out of scope for Prent

These stay in Tusj (AGENTS.md §18–19). They are listed so that they are not mistaken for gaps:
printer configuration storage and the legacy-config migration, printer IDs and selection
(explicit → label type → plugin → first), the `file` "Save as image" printer, the per-printer
queue and lock, persistent print history and reprinting, the `X-Label-*-Mm` header format and
rounding, SNMP network discovery, the Raspberry Pi USB installer and udev rules, label
rendering, fonts, QR codes and symbols, and the REST and frontend contracts.

## 12. Issue #4 outcome (approved 2026-12-05)

Brother's four raster command references were reviewed, with bounded supplementary Brother
support pages. The findings are in [protocols/brother/](protocols/brother/README.md). Summary for
this document:

- **Models:** 18 of the 19 identifiers are covered by a Brother reference. 10 are fully
  documented and 8 partly (named conflicts). `QL-1100NWB` stays unresolved, with no alias
  (D4-1100NWB).
- **Media:** 25 of the 28 identifiers correspond by name to a documented media. 17 are fully
  documented and 8 partly. `18` and `39x90` are undocumented. `62red` corresponds to DK-22251
  (62 mm black/red continuous, QL-800 series), but its raster geometry is undocumented (Q-21,
  BR-HW04). The media available differ by model family
  ([models-and-media §4](protocols/brother/models-and-media.md#4-supported-model-and-media-combinations)).
- **Tusj hardware targets:** QL-700 and QL-820NWB with `62`, `29`, `12`, `38`, `50`, `54` and
  `62x29` are documented combinations, with geometry that matches every regression observation
  in §5.4. `102` is excluded on QL-700 and undocumented on QL-820NWB.
- **Requirements affected:**
  - TC-PJ-04 is resolved by D4-CMP and TC-PJ-08.
  - TC-ST-02 follows D4-PRT, with the exact rule from BR-HW06.
  - TC-CN-06 uses the configurable default in TC-CN-14.
  - TC-ST-01, TC-ST-08 and TC-ST-09 report `sent` (D4-SENT); device-file status is optional
    (D4-DEV).
  - TC-CN-13 is documented only for QL-700 (mass-storage PID and Editor Lite lamp).
  - TC-IM-13 waits for the asymmetric test patterns (D4-ORI, BR-HW01).
- **Gap classification:** see
  [findings.md §7](protocols/brother/findings.md#7-gap-classification). There is **no core SDK
  blocker**. Model- and media-specific gaps block only the named items. BR-HW01 to BR-HW11
  remain.
- **Provenance:** functional values may be used in code and fixtures under provenance decision 5.

## 13. Issue #41 review: mandatory requirements against the production driver

Reviewed on 2026-12-07 for issue [#41](https://github.com/eiaro/prent/issues/41), when the
`brother_ql_raster` driver became available through `prent.Printer`. Every one of the 57
mandatory requirements in §7 is classified by what Prent's **public API** now does:

- **Implemented**: met through `Printer` and the public types, and tested (end to end through
  `Printer` with mock transports in `tests/integration/test_brother_ql_driver.py`, unless the
  evidence column says otherwise). Implemented is not hardware-verified: only the 62 mm
  QL-820NWB orientation labels have been printed (D25-ORI).
- **Partial**: met in part; the gap is named.
- **Missing**: not provided.

Nothing in Tusj was changed or tested. The Tusj-side mapping (for example `brother_ql` to
`brother_ql_raster`, `CutMode.EACH_LABEL` and `Threshold.from_luminance(180)` passed
explicitly, error codes) stays in Tusj (§11).

### 13.1 Matrix

| ID | Status | Evidence, or the gap |
|---|---|---|
| TC-ID-01 | Implemented | Exact, case-sensitive model identifiers; `ql-700` is unknown |
| TC-ID-02 | Partial | Both print through `Printer` in simulation (USB and TCP); QL-820NWB TCP over loopback. Hardware: only the QL-820NWB 62 mm orientation prints; nothing printed on QL-700 (#25) |
| TC-ID-03 | Implemented | Exact media identifiers in all three forms |
| TC-ID-04 | Partial | `12`, `29`, `38`, `50`, `54`, `62` and `62x29` print on both targets. `102` prints on the 1296-dot models only: excluded by Brother on QL-700, unknown on QL-820NWB (R-19). `62red` is rejected as unknown on every model (D19-Q02) |
| TC-ID-05 | Implemented | `UnknownModelError` and `UnknownMediaError` (`QL-9000`, `63`) |
| TC-ID-06 | Implemented | `list_models` and `list_media(driver, model)` in inventory order: 12 models, 233 combinations |
| TC-ID-07 | Partial | All 47 identifiers have an explicit disposition, and the 233 supported combinations print. Six models that Brother documents are not implemented and are rejected with `UnsupportedModelError`: `QL-500`, `QL-560`, `QL-600`, `QL-710W`, `QL-720NW` and `QL-1115NWB` (no black-box observations). Stored configurations with them would stop working (MG-01). `QL-1100NWB` stays unresolved (D4-1100NWB) |
| TC-CN-01 | Implemented | `tcp://host[:port]`; loopback end-to-end test with the installed driver |
| TC-CN-02 | Implemented | `usb://0xVVVV:0xPPPP[/SERIAL]`, reaching the USB transport verbatim; USB tested with a fake PyUSB only |
| TC-CN-03 | Implemented | `file:///dev/usb/lpN` on Linux; FIFO-tested, not with `usblp`; rejected with `ConfigurationError` elsewhere, before anything is sent |
| TC-CN-04 | Implemented | Verbatim, including `tcp://host:`; the D11-STRICT exceptions apply |
| TC-CN-05 | Implemented | Serial selection and ambiguity rejection in the USB transport (fake PyUSB) |
| TC-CN-06 | Implemented | Raw TCP; loopback-tested, not with a printer |
| TC-CN-07 | Implemented | `prent[usb]`; `import prent` and the driver need no PyUSB; CI clean installs |
| TC-CN-08 | Partial | Explicit, documented connect and write timeouts, provisional defaults (D11-TMO). Not bounded: host-name resolution (TCP), device-file system calls, USB enumeration and claiming (decisions 41, 42, 44). Per-printer timeouts need a configured driver object (decision 37) |
| TC-CN-09 | Implemented | One transmission per job; every failure case shows one connection and no rewrite |
| TC-CN-10 | Implemented | Stateless driver; one driver object serves eight printers from eight threads |
| TC-CN-14 | Implemented | Default port 9100, configurable per identifier |
| TC-MD-01 | Implemented | `Printer.media` (identifier, mm width and length, form, colours) and `Printer.printable_area` (dots) |
| TC-MD-02 | Partial | The feed margin is requestable (`PrintOptions.feed_margin_dots`, default the documented 35 dots on continuous tape, 0 on labels) and the documented range is in the Brother catalogue (`get_model(m).continuous_margin_min_dots`). No driver-neutral API reports the effective feed of a job (decision 21); whether the minimum length includes it is open (BR-Q07, BR-HW10) |
| TC-MD-03 | Implemented | `Printer.capabilities.resolution` (300 × 300 dpi for all 12); printable dimensions are per model and media |
| TC-MD-04 | Implemented | `min_length_dots` and `max_length_dots` per model |
| TC-MD-05 | Implemented | Documented dot tables; D29-OEM differences recorded in findings.md; no conflict with the §5.4 observations |
| TC-MD-06 | Implemented | `IncompatibleMediaError` with `support` at `Printer` construction |
| TC-MD-07 | Partial | No numeric difference from §5.4 on the Tusj targets (findings.md §4). The per-pair list of physical changes, and its maintainer approval, need the hardware comparison of #25 |
| TC-IM-01 | Implemented | `RGB`, `L`, `1` (and `LA`, `RGBA`, `P`) at the printable width |
| TC-IM-02 | Implemented | Nothing is rotated |
| TC-IM-03 | Implemented | Wrong width, wrong die-cut length and over-long labels raise `ImageValidationError`; nothing is connected |
| TC-IM-04 | Implemented | `PrintOptions.threshold` reaches preparation |
| TC-IM-05 | Implemented | Centred padding to the model minimum, shown in the preview; BR-Q07 open |
| TC-IM-06 | Implemented | Deterministic preparation and encoding |
| TC-IM-07 | Implemented | `62red` is rejected clearly (`IncompatibleMediaError`, `UNKNOWN`), never printed wrongly. Migration item: stored `62red` configurations stop working (R-10, R-19) |
| TC-IM-08 | Implemented | `Printer.prepare(...).image`: the prepared mode `"1"` label, padded and thresholded |
| TC-IM-10 | Implemented | `print` takes only prepared jobs and sends their payload; preparing a prepared job raises `PreparedJobError` |
| TC-IM-11 | Implemented | Alpha composited over white |
| TC-IM-12 | Implemented | `Threshold.from_luminance(180)`: *L* = 179 prints black through `Printer` |
| TC-IM-13 | Partial | Alignment applied by the driver with the catalogued `H-RLM` rule (D27-ORI, from the official drivers' output on all 12 models); print-verified only on QL-820NWB 62 mm |
| TC-PJ-01 | Implemented | `copies` as consecutive pages of one job, one transmission |
| TC-PJ-02 | Implemented | `CutMode.EACH_LABEL` cuts after every page; physical cutting unverified (BR-HW05) |
| TC-PJ-03 | Implemented | Cutter settings a model cannot carry raise `UnsupportedCapabilityError` before anything is sent. Every catalogued model has auto cut |
| TC-PJ-04 | Implemented | `PREFERRED` (the default) compresses on the seven documented models, uncompressed elsewhere; compressed output unverified on hardware (BR-HW11) |
| TC-PJ-05 | Implemented | Encoder byte-tested; regression against the black-box dataset |
| TC-PJ-06 | Implemented | Continuous, die-cut and round labels through `Printer`; unverified on hardware |
| TC-PJ-08 | Implemented | `DISABLED`, `PREFERRED`, `REQUIRED` per model |
| TC-ST-01 | Implemented | `SENT` with `COMPLETED` over every transport |
| TC-ST-02 | Implemented | `PRINTED` is never reported: no status is read. Over USB, Tusj loses the `printed` it can report today |
| TC-ST-03 | **Missing** | No status decoding: printer errors (no media, cover open, wrong media) are not reported; a job is `SENT` |
| TC-ST-04 | Implemented | `NOT_STARTED` failures raised; ambiguous and partial transmissions `UNKNOWN` with `INTERRUPTED`, close failures `UNKNOWN` with `COMPLETED`; never resent |
| TC-ST-05 | Implemented | Configuration, option, image and connection-string errors are raised before any connection |
| TC-ST-06 | **Missing** | USB status decoding for QL-700 (with TC-ST-03) |
| TC-ST-07 | Implemented | Every error is a `PrentError`, causes chained |
| TC-ST-08 | Partial | `Printer.status()` raises `UnsupportedCapabilityError` (`UNSUPPORTED`) for every transport, and every result is `SENT`, as documented. `capabilities.status_reporting` describes the model (`SUPPORTED`: it has a status packet), not this driver; there is no per-transport status query |
| TC-PK-01 | Partial | Builds and clean pip installs verified in CI on Python 3.11–3.14; not yet published to PyPI (release step) |
| TC-PK-02 | Implemented | No GPL or `brother-ql*` dependency; no runtime dependency at all |
| TC-PK-03 | Implemented | Pillow 10.4.0 floor tested in CI, including the end-to-end driver tests |
| TC-PK-04 | Implemented | MIT `LICENSE` in sdist and wheel; no third-party runtime code to notice |
| TC-PK-05 | Implemented | `import prent` loads no driver, Pillow or PyUSB |

**Totals:** 46 implemented, 9 partial (TC-ID-02, TC-ID-04, TC-ID-07, TC-CN-08, TC-MD-02, TC-MD-07, TC-IM-13, TC-ST-08, TC-PK-01), 2 missing (TC-ST-03, TC-ST-06).

### 13.2 What this means for Tusj (#14)

Tusj can replace `brother-ql-next` for the documented targets in simulation: identifiers,
connections, preview, copies, cutting, compression and threshold are covered through the public
API, and failures are reported more conservatively than today (R-05, R-06). Before Tusj
switches over:

- **Status (TC-ST-03, TC-ST-06).** Without status decoding, USB jobs are `sent`, never
  `printed`, and printer errors are not reported. Tusj's `printer_error` path has no source.
  *Addressed in simulation by issue #43: see §14.*
- **Identifiers (TC-ID-07, TC-ID-04, TC-IM-07).** Stored configurations with `QL-500`,
  `QL-560`, `QL-600`, `QL-710W`, `QL-720NW`, `QL-1115NWB`, `62red`, `18`, `39x90`, `QL-700` +
  `102` or `QL-820NWB` + `102` are rejected. Tusj should show an actionable error when they are
  used (R-01, R-03).
- **Hardware (TC-ID-02, TC-MD-07, TC-IM-13).** The physical comparison of #25 (cutting,
  feed, compression, die-cut and multi-page output on QL-700 over USB and QL-820NWB over TCP).
- **Feed for previews (TC-MD-02).** Tusj can take the 35-dot default from the Brother
  catalogue, or pass `feed_margin_dots`; a driver-neutral report of the effective feed is not
  available.

## 14. Issue #43 update: status and outcome verification

Updated on 2026-12-07 for issue [#43](https://github.com/eiaro/prent/issues/43) (architecture
decision 58). Only the status rows of §13.1 change; the evidence is
`tests/integration/test_brother_ql_status.py` and `tests/unit/test_brother_ql_raster_status.py`,
with mock transports and status packets built from the documented layout. **Simulation only:**
no status packet has been read from a printer (BR-HW03, BR-HW06).

| ID | Status | Evidence, or the gap |
|---|---|---|
| TC-ST-01 | Implemented | Unchanged: `SENT` with `COMPLETED` over TCP and the device file, and over USB without a reported error |
| TC-ST-02 | Implemented | `PRINTED` still never reported: completion evidence is collected over USB but no model's rule is verified (D4-PRT, BR-HW06; `COMPLETION_VERIFIED_MODELS` is empty). Over USB, Tusj still loses the `printed` it reports today; it gains `failed` |
| TC-ST-03 | Implemented | Over USB: printer errors before a job raise `PrinterError` (`NOT_STARTED`, nothing sent); after it they give `FAILED` with `PrinterError.conditions`. Stable codes (`no_media`, `cover_open`, `replace_media`, `cutter_jam`, …) with descriptions; undefined bits as `unknown_error_<byte>_bit_<bit>`. Not over TCP or the device file. Wrong media is reported on the newer families and, from a hardware observation, on QL-700 (issue #46); on the other V6 models the bit is unresolved (BR-C15) and reported as unknown. QL-700 also reports `no_media` for a reply without media and an open cover as `cover_open` before a job |
| TC-ST-06 | Partial | Decoding for QL-700 and every catalogued model over USB, in simulation. Hardware: BR-HW03 |
| TC-ST-08 | Implemented | `Printer.status_capabilities()`: per model and connection, `query`, `job_errors`, `completion` and a description; USB `SUPPORTED`, `SUPPORTED`, `UNKNOWN`; TCP all `UNKNOWN`; device file all `UNSUPPORTED`. `capabilities.status_reporting` stays the model's |
| TC-ST-09 | (optional) | Unchanged: device-file outcome `SENT` (D4-DEV) |
| TC-ST-10 | (optional) | `Printer.status()` over USB: errors, state, loaded media, notices, raw packet. Over TCP rejected (`UNKNOWN`, BR-HW08), so Tusj's `GET /printers/status` for network printers still needs a plain connection test |

**Totals (§13.1 with these rows):** 48 implemented, 9 partial (TC-ID-02, TC-ID-04, TC-ID-07,
TC-CN-08, TC-MD-02, TC-MD-07, TC-IM-13, TC-ST-06, TC-PK-01), 0 missing.

For Tusj: `PrinterError` raised by `print` means nothing was sent (not printed); a `FAILED`
result means the printer reported an error after receiving the job, and pages may have printed
(BR-Q12). `printer_error` can be fed from `conditions`. Over USB a print now waits for the
printer's status after transmission: it returns as soon as the last page's completion sequence
or an error arrives, and otherwise after about 35 s with the defaults (`completion_timeout`
30 s plus one 5 s read timeout). A job write confirmed to have transferred nothing still raises
`NOT_STARTED` (TC-ST-04), the status request does not count as job data. Since issue #47 status
is also read while a USB job is being sent; a printer error reported then stops the job, which
is `FAILED` with `INTERRUPTED` submission: pages may have printed, and nothing is resent.

## 15. Issue #49 update: QL-700 completion over USB

Updated on 2026-12-07 for issue [#49](https://github.com/eiaro/prent/issues/49) (architecture
decision 60), after a passing hardware smoke test on a QL-700 over USB
([hardware-verification.md](hardware-verification.md#completion-qualified-for-ql-700-over-usb-issue-49)).

| ID | Status | Evidence, or the gap |
|---|---|---|
| TC-ST-02 | Implemented | `PRINTED` for QL-700 over USB when every page's completion and the return to receiving arrive without an error. Over USB, Tusj regains the `printed` it reports today for QL-700. Every other model, and QL-700 over TCP or the device file, stays `SENT` |
| TC-ST-08 | Implemented | As in §14, except QL-700 over USB: `completion` `SUPPORTED` |

Totals unchanged. For Tusj: `printed` is the printer's completion report, not an inspection of
the label; incomplete evidence is `sent`, a printer error `failed` (pages may have printed).
