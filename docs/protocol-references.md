# Protocol references

Every protocol behaviour implemented in Prent must trace to an entry here. Record the exact
document, its revision, where it was obtained and which models it covers. Do not record a
document as reviewed until someone has actually read it for the relevant behaviour.

## Status

Brother QL raster documentation was reviewed for issue #4 on 2026-12-05. The findings are in
[protocols/brother/](protocols/brother/README.md). They were approved by the maintainer on
2026-12-05. Functional values from these references may be used in code and fixtures under
[provenance decision 5](provenance.md#5-manufacturer-protocol-documentation-for-functional-interfaces).
Brother has not licensed or endorsed Prent. Implemented from these references so far (issue #19):
the model and media values for QL-700 (`BRO-QL-V6`) and QL-820NWB (`BRO-QL800-R101`) with seven
media, in `src/prent/drivers/brother_ql_raster/`, each citing its reference and page. Issue #23
adds uncompressed single-page raster encoding for continuous media on those two models
(`commands.py`, `raster.py`, `job.py`), from the command values summarised in
[raster-protocol.md](protocols/brother/raster-protocol.md); raster orientation is not
established (BR-HW01). Status decoding and execution are not implemented yet. Issue #27 adds the
black-box reference dataset below as test evidence; no runtime value comes from it yet. On its
evidence the maintainer decided the raster orientation rule `H-RLM` (D27-ORI).

## Entry format

| Field | Meaning |
|---|---|
| ID | Stable short reference used in code comments and tests, e.g. `BRO-RASTER-QL800` |
| Title | Exact document title |
| Publisher | Manufacturer or standards body |
| Revision / date | As printed in the document |
| Obtained from | URL or channel, and date retrieved |
| Models covered | Exactly as the document states |
| Terms | Any redistribution or usage terms. Do not commit the document itself unless its terms allow it |
| Reviewed for | Which behaviours have been checked against it |

## Brother QL

Detailed findings, per model family and media, are in
[protocols/brother/](protocols/brother/README.md). Only the reference register is kept here.
All documents were retrieved on 2026-12-05 from `download.brother.com` and are **not** committed
(usage conditions: [protocols/brother/README.md](protocols/brother/README.md#usage-conditions-of-the-documents-summary-not-legal-advice)).

### Primary references (raster)

| ID | Title | Revision / date | Obtained from | Models covered (as stated) | SHA-256 | Terms | Reviewed for |
|---|---|---|---|---|---|---|---|
| `BRO-QL-V6` | Brother QL Series Command Reference | Version 6.0, 2011-10-03 | <https://download.brother.com/welcome/docp000678/cv_qlseries_eng_raster_600.pdf>, 2026-12-05 | QL-500/550/560/570/580N/650TD/700/1050/1060N | `3d0d15f8e9f1af729c9200743ef56767064f8028a7471a122e4678e5435e0a0f` | No reproduction without prior approval (p.3) | Full read: commands, geometry, lengths, feed, status, flows, USB |
| `BRO-QL600-R102` | Software Developer's Manual – Raster Command Reference | Version 1.02, 2019-01-29 | <https://download.brother.com/welcome/docp000698/cv_ql600710720_eng_raster_102.pdf>, 2026-12-05 | QL-600/QL-710W/QL-720NW | `331b5140d9311bc6bf8cec383adea51150cdd905ae3e03dbf9baf19500562ba3` | Condition of Use (p.3) | Full read, as above |
| `BRO-QL800-R101` | Software Developer's Manual – Raster Command Reference | Version 1.01 (© 2016) | <https://download.brother.com/welcome/docp100278/cv_ql800_eng_raster_101.pdf>, 2026-12-05 | QL-800/810W/820NWB | `66c4949f4a3080d9fa5b0a65518d19457c5d58d04c9bcd83d77b48bbc27fefbf` | Condition of Use (p.3) | Full read, as above, plus two-colour commands |
| `BRO-QL1100-R100` | Software Developer's Manual – Raster Command Reference | Version 1.00 (© 2017; support-site date 2018-02-16) | <https://download.brother.com/welcome/docp100366/cv_ql1100_eng_raster_100.pdf>, 2026-12-05 | QL-1100/1110NWB/1115NWB | `efb9711a2d9be5d82ced9ba11e424c3243bf61830d108ff2a5798df2fd41cce7` | Condition of Use (p.3) | Full read, as above |

Applicability of the 19 Tusj model identifiers: [models-and-media.md §2](protocols/brother/models-and-media.md#2-model-to-reference-applicability-matrix-19-identifiers).
`QL-1100NWB` is covered by **no** reference (BR-Q01).

### Future-protocol references (registered, not analysed)

| ID | Title | Revision | Obtained from | Models covered | SHA-256 | Terms | Reviewed for |
|---|---|---|---|---|---|---|---|
| `BRO-QL820-ESCP101` | Software Developer's Manual – ESC/P Command Reference | Version 1.01 (© 2017) | <https://download.brother.com/welcome/docp100306/cv_ql820_eng_escp_101.pdf>, 2026-12-05 | QL-810W/820NWB | `fe5e3b6944f223710e540225027ffe425fd484e489fd3a6e508cd623331de955` | Condition of Use (p.3) | Cover, copyright and terms only |
| `BRO-QL820-PTT102` | Software Developer's Manual – P-touch Template Command Reference | Version 1.02 (© 2017) | <https://download.brother.com/welcome/docp100307/cv_ql820_eng_ptemp_102.pdf>, 2026-12-05 | QL-810W/820NWB | `b0d07f3b3d9b4124977b1051be8161eaa60b6b087eebd32c07df27098fd0d9f9` | Condition of Use (p.3) | Cover, copyright and terms only |
| `BRO-TD4-R103` | Software Developer's Manual – Raster Command Reference | Version 1.03 (2025-10-01 in its update history) | <https://download.brother.com/welcome/docp100429/cv_td4000d_eng_raster_103.pdf>, 2026-12-05 | TD-4 series (TD-4210D … TD-4550DNWBFC; see the README) | `3163b36ff9669b25976c5713da0960a935705456f75cbddb627b818becd2cc8f` | Condition of Use (p.3) | Cover, copyright, terms and update history only |

### Supplementary manufacturer sources

Official Brother web pages, used under decision 5 to fill factual gaps in a bounded way. They
are not command references. Each was read once on 2026-12-05.

| ID | Page | URL | Used for |
|---|---|---|---|
| `BRO-WEB-QL800-SUPPLIES` | Consumables & Accessories, QL-800 | <https://support.brother.com/g/b/colist.aspx?c=eu_ot&cao=tcdk&lang=en&prod=lpql800euk> | DK-22251 description (models-and-media §3.1) |
| `BRO-WEB-FAQ-2COLOUR` | FAQ "2-colour Printing is not possible." (`faqp00100320_000`, dated 18/03/2026; related models QL-800, QL-810W/810Wc, QL-820NWB/820NWBc) | <https://support.brother.com/g/b/faqend.aspx?c=gb&faqid=faqp00100320_000&lang=en&prod=lpql820nwbeuk> | Two-colour model scope and restrictions (raster-protocol §5) |
| `BRO-WEB-FAQ-EDLITE` | FAQ "Printing is not possible. (P-touch Editor5.3 for Mac)" (`faqp00000659_005`, dated 13/11/2020) | <https://support.brother.com/g/b/faqend.aspx?c=eu_ot&faqid=faqp00000659_005&lang=en&prod=lpql700euk> | Editor Lite lamp and button (status-and-transports §3.3) |
| `BRO-WEB-QL820NWB-SPEC` | Specifications, QL-820NWB | <https://support.brother.com/g/b/spec.aspx?c=as_ot&lang=en&prod=lpql820nwbeas> | Head, resolution, interfaces, cutter (models-and-media §2) |

Seen on Brother's support site but not retrieved: QL-1100-series *ESC/P Command Reference* 1.00
and *P-touch Template Command Reference* 1.00 (URLs in the README).

### Questions from M1 planning, and where they are answered

| Question | Answered in |
|---|---|
| Print-head width in dots and resolution, per model | models-and-media §1–2 |
| Raster line length and alignment, per model | models-and-media §1, §6.2; raster-protocol §3 (orientation open, BR-C03) |
| Minimum and maximum print length | models-and-media §2, §6.5 |
| Compression modes supported, per model | raster-protocol §4.3 |
| Two-colour raster encoding | raster-protocol §5 (QL-800 series only; media undocumented) |
| Status packet layout and error bits | status-and-transports §1 |
| QL-800-series USB behaviour, Editor Lite, status differences | status-and-transports §1, §3.3 (Editor Lite undocumented) |
| USB vendor/product identifiers | status-and-transports §3.1 |

## USB

Standards used by the USB transport (`src/prent/transports/usb.py`, issue #17). The transport
uses only the interface class, subclass and protocol codes and the bulk-endpoint requirements
below; it implements no printer command.

| ID | Title | Publisher | Revision / date | Obtained from | SHA-256 | Terms | Reviewed for |
|---|---|---|---|---|---|---|---|
| `USBIF-PRINT-11` | Universal Serial Bus Device Class Definition for Printing Devices | USB Implementers Forum | Version 1.1, January 2000 | <https://www.usb.org/sites/default/files/usbprint11a021811.pdf>, 2026-12-05 | `d7c52da77bebf66c6f7888b5f3b5f297d631e399cab3f032e7c300e1d2eeb13f` | USB-IF document; not committed | §3.2 (interfaces: unidirectional with bulk OUT, bidirectional with bulk OUT and bulk IN, IEEE 1284.4; several printer interfaces as alternate settings), §5.3 (interface descriptor: class 07h, subclass 01h, protocol 01h/02h/03h, FFh vendor-specific), §5.4 (endpoints) |

Values used: `bInterfaceClass` 07h, `bInterfaceSubClass` 01h, `bInterfaceProtocol` 01h
(unidirectional) and 02h (bidirectional); protocol 03h (IEEE 1284.4) is deliberately not used
because its data is framed by IEEE 1284.4, and other values are not defined for raw printing in
this revision. The transfer-type and direction bits of endpoint descriptors are read as PyUSB
defines them (`usb.util.ENDPOINT_TYPE_BULK`, `usb.util.ENDPOINT_IN`).

## Black-box reference dataset

Observations of what official Brother drivers emit, made in Prent's private laboratory (issue
#27). They are evidence class [B]: neither a manufacturer specification nor hardware
verification. Review, provenance and regeneration:
[protocols/brother/blackbox-reference.md](protocols/brother/blackbox-reference.md).

| ID | Fixture | Content | Produced by | Schema | SHA-256 | Reviewed for |
|---|---|---|---|---|---|---|
| `PRENT-LAB-BB1` | `tests/fixtures/brother_ql/blackbox/observations.json` | 624 conformant observations (417 baseline geometry, 153 functional, 54 multi-page) of 12 official Brother Linux driver sets: QL-550/570/580N/650TD/700/1050/1060N/800/810W/820NWB/1100/1110NWB | `prent-lab`, `make reference` → `exports/prent-ci/observations.json`, exported 2026-12-06 | 1, `review_required: true` | `69b4b23557b8cabd015fd93c70d1c5669c168b43cf2f57ccfdb425318032fddf` | Every observation against the pin tables, die-cut lengths, compression support and decisions in `protocols/brother/`; BR-C21 (resolved by D27-ORI), BR-C22 to BR-C26 |

No raw capture, command stream or driver material is committed; captures appear only as SHA-256
digests. Driver package versions are recorded in the laboratory, not here (V-6).

## Captured traffic

Captured protocol traffic may confirm or supplement documented behaviour, under the fixture
rules in [provenance.md](provenance.md#3-captured-protocol-traffic-as-test-fixtures). A capture
does not replace a documentation reference: where behaviour is observed only in captures,
record it here as *observed, undocumented* together with the model and firmware.

| ID | Fixture path | Model | Firmware | Transport | Captured by / date | Behaviour shown |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — |

## Future drivers

Zebra ZPL/EPL, Intermec/Honeywell IPL/Fingerprint/Direct Protocol and TSC TSPL references are
recorded here when those drivers are scheduled.
