# Brother QL raster protocol: documentation foundation

> **Archived historical record.** See the [current driver reference](../../reference/brother-ql/README.md).

Status: **approved** by the project maintainer on 2026-12-05, with the decisions recorded in
[findings.md §0](findings.md#0-maintainer-decisions-2026-12-05) (issue
[#4](https://github.com/eiaro/prent/issues/4)).
This directory summarises, in Prent's own words, what Brother's official raster command
references say. It is the source for the Prent issues that build the model registry, media
registry, raster encoder, status decoder and transports. Implemented so far: the model and
media registry for QL-700 and QL-820NWB with seven monochrome media (issue
[#19](https://github.com/eiaro/prent/issues/19), `src/prent/drivers/brother_ql_raster/`),
extended to the 12 black-box models and 25 media, 233 supported combinations (#29,
[models-and-media.md §9](model-and-media-investigation.md#9-catalogue-issue-29)), image preparation (#21),
and uncompressed single-page raster encoding for continuous media under an explicit
orientation, with BR-HW01 diagnostic payloads (#23). No status
decoding or printing is implemented. The raster orientation is decided (D27-ORI, #27): `H-RLM`
is the implementation rule, with the official drivers' raster output as the reference; the
62 mm QL-820NWB prints (#25) are consistent with it.

These pages contain **no copied text, tables, screenshots or diagrams** from Brother's manuals.
The numbers in them are factual values (byte codes, dot counts) re-arranged by Prent per
identifier and per head family, with page references so a reviewer can check each one. Under
[provenance decision 5](../../provenance.md#5-manufacturer-protocol-documentation-for-functional-interfaces)
these functional values may be used in Prent code and independently generated fixtures. Brother
has not licensed or endorsed Prent, and no formal legal clearance has been obtained.

## Pages

| Page | Content |
|---|---|
| [models-and-media.md](model-and-media-investigation.md) | Model-to-reference matrix (19 identifiers), media-to-reference matrix (28 identifiers), resolution, head width, printable geometry, alignment, feed, minimum/maximum lengths, model × media combinations |
| [raster-protocol.md](../../reference/brother-ql/raster-protocol.md) | Job structure, initialisation and per-page command sequences, print-information command, raster rows and bit order, compression, two-colour printing, cutting, multi-page jobs |
| [status-and-transports.md](../../reference/brother-ql/status-and-transports.md) | 32-byte status packet, error bits, phases and notifications, print-completion evidence, USB identifiers and endpoints, mass-storage / Editor Lite, network and Linux device-file limitations |
| [findings.md](findings.md) | Maintainer decisions, conflicts inside and between the references, open questions, the list of specifications that need physical verification, comparison with Tusj's regression observations, gap classification and the coverage summary |
| [blackbox-reference.md](blackbox-reference.md) | Review of the black-box reference dataset (issue #27): provenance and regeneration, validation, the disposition of all 624 observations, geometry and orientation discrepancies, coverage |

## Primary references

All four were downloaded on **2026-12-05 08:44 UTC** from the URLs below (HTTP 200,
`application/pdf`). The files were kept outside the repository and are **not** committed.

| Ref ID | Title as printed | Revision / date | Models named on the cover | Pages | SHA-256 |
|---|---|---|---|---|---|
| `BRO-QL-V6` | Brother QL Series Command Reference | Version 6.0, October 3, 2011 (© 2011) | QL-500/550/560/570/580N/650TD/700/1050/1060N | 38 | `3d0d15f8e9f1af729c9200743ef56767064f8028a7471a122e4678e5435e0a0f` |
| `BRO-QL600-R102` | Software Developer's Manual – Raster Command Reference | Version 1.02 (update history: 1.01 2013-03-21, 1.02 2019-01-29 "QL-600 added"; © 2013–2019) | QL-600/QL-710W/QL-720NW | 51 | `331b5140d9311bc6bf8cec383adea51150cdd905ae3e03dbf9baf19500562ba3` |
| `BRO-QL800-R101` | Software Developer's Manual – Raster Command Reference | Version 1.01 (© 2016; no update history) | QL-800/810W/820NWB | 52 | `66c4949f4a3080d9fa5b0a65518d19457c5d58d04c9bcd83d77b48bbc27fefbf` |
| `BRO-QL1100-R100` | Software Developer's Manual – Raster Command Reference | Version 1.00 (© 2017; listed on Brother's support site with release date 02/16/2018) | QL-1100/1110NWB/1115NWB | 53 | `efb9711a2d9be5d82ced9ba11e424c3243bf61830d108ff2a5798df2fd41cce7` |

URLs:

- `BRO-QL-V6`: <https://download.brother.com/welcome/docp000678/cv_qlseries_eng_raster_600.pdf>
- `BRO-QL600-R102`: <https://download.brother.com/welcome/docp000698/cv_ql600710720_eng_raster_102.pdf>
- `BRO-QL800-R101`: <https://download.brother.com/welcome/docp100278/cv_ql800_eng_raster_101.pdf>
- `BRO-QL1100-R100`: <https://download.brother.com/welcome/docp100366/cv_ql1100_eng_raster_100.pdf>

Official support entry point: <https://support.brother.com/g/b/manualtop.aspx?c=us&lang=en&prod=lpql1110nwbeus>.
On 2026-12-05 that page (model label "QL-1110NWB/ 1110NWBc") listed `BRO-QL1100-R100` as
*Raster Command Reference*, version 1.00, and did not mention "QL-1100NWB".

## Future-protocol references (registered only)

Registered for later work. They were downloaded and hashed to record what exists, and only
their cover, copyright and usage-condition pages were read. No implementation-oriented
analysis was done.

| Ref ID | Title as printed | Revision | Models on cover | Pages | SHA-256 | URL |
|---|---|---|---|---|---|---|
| `BRO-QL820-ESCP101` | Software Developer's Manual – ESC/P Command Reference | Version 1.01 (© 2017) | QL-810W/820NWB | 121 | `fe5e3b6944f223710e540225027ffe425fd484e489fd3a6e508cd623331de955` | <https://download.brother.com/welcome/docp100306/cv_ql820_eng_escp_101.pdf> |
| `BRO-QL820-PTT102` | Software Developer's Manual – P-touch Template Command Reference | Version 1.02 (© 2017) | QL-810W/820NWB | 102 | `b0d07f3b3d9b4124977b1051be8161eaa60b6b087eebd32c07df27098fd0d9f9` | <https://download.brother.com/welcome/docp100307/cv_ql820_eng_ptemp_102.pdf> |
| `BRO-TD4-R103` | Software Developer's Manual – Raster Command Reference | Version 1.03 (update history to 01/10/2025; © 2019) | TD-4415D/4425DN/4525DN/4455DNWB/4555DNWB, TD-4215D, TD-4425DNF/4555DNWBF, TD-4410D/4420DN/4510D/4520DN/4550DNWB, TD-4210D, TD-4420DNFC/4550DNWBFC | 59 | `3163b36ff9669b25976c5713da0960a935705456f75cbddb627b818becd2cc8f` | <https://download.brother.com/welcome/docp100429/cv_td4000d_eng_raster_103.pdf> |

Two further documents were seen listed on the support page above but were **not** downloaded
or read: *ESC/P Command Reference* 1.00
(`https://download.brother.com/welcome/docp100367/cv_ql1100_1110_eng_escp_100.pdf`) and
*P-touch Template Manual/Command Reference* 1.00
(`https://download.brother.com/welcome/docp100368/cv_ql1100_1110_eng_ptemp_100.pdf`), both for
the QL-1100 series. `BRO-TD4-R103` covers the TD-4 family, not QL printers. It is registered
because it was requested, not because any QL model depends on it.

## Usage conditions of the documents (summary, not legal advice)

- `BRO-QL600-R102`, `BRO-QL800-R101`, `BRO-QL1100-R100` and all three future references
  (p. 3 of each) share the same *Condition of Use*. In summary, use and reproduction are allowed
  only as needed for the reader's own use of their own printer. Copying for other purposes,
  modifying, translating, adapting or redistributing the documentation is not allowed, and
  copyright notices must stay intact. The documents carry no warranty, and Brother accepts no
  liability for software developed from them.
- `BRO-QL-V6` (p. 3) states that the material must not be reproduced, in part or in full, without
  prior approval, and that it is provided as is with no responsibility for its content.

How these contractual conditions apply to an independently distributed MIT SDK remains
**uncertain**. The maintainer has accepted that residual risk and approved independent
implementation of the functional interface
([provenance decision 5](../../provenance.md#5-manufacturer-protocol-documentation-for-functional-interfaces):
protection of expression, independent implementation of function). This directory therefore
still:

- does not commit or link mirrored copies of the PDFs, only Brother's own URLs;
- contains no quotations beyond short command or field names needed to identify a command;
- does not reproduce Brother's tables, figures, examples or flow charts. Values are re-organised
  per Prent identifier, and flows are described in Prent's own words.

Supplementary Brother web pages (consumables list, FAQs, specifications) were also used to
fill specific gaps. They are registered in
[protocol-references.md](../../reference/protocol-references.md#supplementary-manufacturer-sources).

## Method

1. The PDFs were downloaded into a scratch directory outside the repository and hashed with
   `sha256sum`.
2. Text was extracted locally with `pdftotext` 4.06 (xpdf) in `-layout` and `-raw` modes. No
   page renderer was available, so diagrams were interpreted only through the positions of
   their text labels. Every conclusion drawn that way is marked as unresolved.
3. Each primary reference was read in full: commands, page-size and pin tables, feed and length
   limits, status definitions, flow charts and USB appendix.
4. Transcribed pin tables were checked arithmetically (left + printable + right = head pins)
   with a temporary local script that was not committed. Inconsistencies found this way are
   recorded as conflicts, not corrected.
5. No GPL implementation (`brother_ql`, `brother-ql-next`, `ohbrother` or any other) was opened
   or consulted. No value comes from a GPL table. The `brother-ql-next` identifier strings were
   used only as the list of names to map (approved decision 4 and D-IDS).

## Evidence classes

Every finding in this directory carries one of these tags:

| Tag | Meaning |
|---|---|
| **[M]** | Manufacturer-documented: stated in the cited Brother reference |
| **[D]** | Independently derived by Prent from [M] facts: arithmetic, unit conversion, consistency checks, or an interpretation of notation that is explained where it is used |
| **[H]** | Hardware observation by Prent: a physical print or a direct physical observation recorded in [hardware-verification.md](hardware-investigations.md). First records: QL-820NWB, issue #25 |
| **[E]** | External implementation reference: what a reviewed, permissively licensed implementation does or documents ([provenance decision 6](../../provenance.md#6-reviewed-external-implementations-as-technical-references)). Never hardware verification; may inform a provisional decision only when corroborated |
| **[X]** | External hardware observation reported by another project or its users, unverified by Prent ([provenance decision 6](../../provenance.md#6-reviewed-external-implementations-as-technical-references)). Never hardware verification; may inform a provisional decision only when corroborated |
| **[B]** | Black-box observation by Prent: what an official Brother driver emits, observed in Prent's laboratory ([blackbox-reference.md](blackbox-reference.md)). Evidence about driver output, not a manufacturer specification and never hardware verification. Does not establish support, and a missing driver option establishes nothing. A conflict with [M], [D] or [H] is recorded, not resolved by choosing a side. *Approved by the maintainer 2026-12-06 (issue #27, D27-BB)* |
| **[T]** | Tusj regression observation (tusj-compatibility.md §5.4): compared here, never used as a source |
| **[U]** | Unresolved: undocumented, ambiguous or conflicting. Needs a decision, more documentation or hardware |

## Citation convention

Citations name the reference ID, the section number in the document and the **PDF page index**
(1-based, as a PDF viewer shows it). That index differs from the printed folio: printed page =
PDF page − 1 for `BRO-QL-V6`, − 5 for `BRO-QL600-R102`, and − 4 for `BRO-QL800-R101` and
`BRO-QL1100-R100`. Example: `QL800 §2.3.4 p.20–21`. Short forms used: **V6**, **QL600**,
**QL800**, **QL1100**.

## Requirement traceability

Each finding names the Tusj compatibility requirements (`TC-…`) and open questions (`Q-…`) from
[tusj-compatibility.md](../tusj-compatibility.md) that it serves. The outcome for each of the
13 open questions is summarised in [findings.md §5](findings.md#5-tusj-open-questions-q-02q-15).
