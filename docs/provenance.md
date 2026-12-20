# Source provenance

Prent is MIT-licensed. Every piece of code, data and test fixture must be something the
project has the right to distribute under that licence. This document records where things
came from. It is maintained alongside the code (AGENTS.md §3).

This document records facts and process. It is not a legal opinion, and nothing here claims
legal compliance beyond what the recorded evidence supports.

## Brother P-touch raster

The project maintainer approved all three [Brother raster references](reference/protocol-references.md#brother-p-touch)
individually under decision 5 on 2026-12-20 in the implementation conversation for
[#67](https://github.com/eiaro/prent/issues/67). Each carries Brother's Condition
of Use restricting copying to personal printer use and restricting adaptation and
redistribution. The same residual risk as decision 5 applies. Prent independently
implements functional command fields, pin positions, tape limits and status
semantics. No manual content or third-party implementation is distributed.

| Source | Approved by | Scope |
| --- | --- | --- |
| BRO-PT-H500 v1.11 | Project maintainer, 2026-12-20 | Functional facts under decision 5 |
| BRO-PT-E550 v1.02 | Project maintainer, 2026-12-20 | Functional facts under decision 5 |
| BRO-PT-P900 v1.02 | Project maintainer, 2026-12-20 | Functional facts under decision 5 |

The maintainer also approved the [supplemental Brother sources](reference/protocol-references.md#bro-pt-speed)
on 2026-12-20 under decision 5. The public specification pages, 2016
catalogue and Cube Plus product sheet supply numeric speed and resolution
facts for completion timing and capability reporting. No redistribution
rights are assumed for those materials.

The maintainer supplied independent Bluetooth HCI observations from the OEM app
on a Pixel 7 Pro, 2026-12-19/20, PT-P300BT with 9 mm tape. Firmware and app
versions were unavailable. Synthetic text and a known RGB frame established
the observed command order, placement, status sequence and finishing flags
in [#62](https://github.com/eiaro/prent/issues/62). The private v2 package
supplied the local comparison and physical test input. No redistribution
rights are assumed.
Public tests construct synthetic patterns and status records independently.

On 2026-12-20, the native Rust driver at `90abb50` printed the capture 02
source on the maintainer's PT-P300BT over Windows Bluetooth SPP. The
[hardware record](reference/hardware-verification.md#pt-p300bt-over-windows-bluetooth-spp)
combines the driver's timed status observations with the maintainer's visual
comparison against the OEM print. The private archive, image, job streams
and full status logs remain outside Git and distributions.

## Original DYMO Rhino 6000

The Rust implementation uses the functional findings of
[research #61](https://github.com/eiaro/prent/issues/61) and the private
`rhino6000-handoff-v2.zip` reference. The independent prototype supplied
9 mm printing and timing observations. Windows GDI capture 19 supplied
placement, feed and the complete 5,465-byte comparison, including the
second zero-length command after 75 trailer columns. Windows WinUSB tests
demonstrated native printing, discovery, status and segmented transfers on
the tested labels. No OEM code, private fixtures or prototype
runtime dependencies are distributed.

The 9 mm comb indicated an approximate window of dots 30–91. The OEM
44–93 frame clipped its lower border, while 44–83 was intact. A physical
120 × 50 frame at 36–85 printed completely with clearance at both tape
edges. This supports production origin 36 for the tested 9 mm cassette.
Minor discontinuities at one consistent head position suggest a possible
weak thermal element. Cassette variation and mechanical tolerances remain
unqualified. Corrected production output therefore differs in placement
from capture 19. Its independent golden comparison remains pinned to
OEM origin 44 and unchanged image bytes.
See the [cutter findings and separate 6500 evidence](reference/rhino-cut.md).

To repeat the optional test, extract `tests/fixtures/gdi-9mm` from the
handoff outside the repository. Set `RHINO_GDI_DIR` to that directory
containing `source.png` and `19-corrected-wire.bin`. With Pillow installed,
write 480 × 50 row-major RGB8 pixels without a header, padding or inversion.

```python
import os
from pathlib import Path
from PIL import Image

root = Path(os.environ["RHINO_GDI_DIR"])
with Image.open(root / "source.png") as image:
    assert image.size == (480, 50)
    (root / "source.rgb").write_bytes(image.convert("RGB").tobytes())
```

Run `cargo test --locked -p prent --lib oem_placement_reference -- --ignored`
for the binary-identical reference at the original OEM origin 44. The
production driver uses origin 36, which physical evidence supports, so its
stream is intentionally different in raster placement.
Run `cargo test --locked -p prent --test dymo_rhino gdi_reference -- --ignored`
for the production submission path.
The production-path mock decodes each transfer with persistent offset and
length and checks every head dot and image pixel at origin 36. The separate
OEM reference test verifies binary identity at origin 44.

## Policy summary

- Protocol implementations are written from official manufacturer documentation and other
  independently obtained factual specifications, listed in
  [protocol-references.md](reference/protocol-references.md).
- Code from GPL-licensed projects is never copied, translated, mechanically restructured or
  used as an implementation template. This includes `brother_ql`, `brother-ql-next` and
  `ohbrother`.
- Those projects may be consulted only to learn *what users expect* (for example, which model
  or media identifiers Tusj users already configure). Any such use is recorded below, and any
  use beyond that requires a documented, approved assessment first.
- Third-party copyright and licence notices are preserved, and listed in a `NOTICE`/third-party
  file when the first third-party material is added.
- Permissively licensed implementations may be consulted as technical references after a
  recorded provenance review (decision 6). Their code, tables and output are not copied.
- If provenance or licensing is uncertain, the affected work stops and the uncertainty is
  recorded under *Open questions*.

## Approved decisions

Approved by the project maintainer on 2026-12-04.

### 1. Model and media identifiers

Existing model and media identifiers that Tusj needs for interoperability are preserved, so
users do not have to reconfigure printers. Identifier *names* are interface conventions.

All technical specifications behind an identifier (print-head width, printable area, dot
dimensions, margins, feed, colour support, media codes and similar) are derived independently
from official manufacturer documentation and recorded in
[protocol-references.md](reference/protocol-references.md). GPL implementation tables are never copied,
transcribed or used as a checklist to fill in values.

Where an identifier cannot be mapped to manufacturer documentation, it is recorded as unknown
or unsupported rather than filled from a GPL source.

### 2. Review and approval

- The agent or contributor adding a source documents it here and performs an initial
  provenance review: what was used, from where, under what terms, and how it shaped the code
  or data.
- The **project maintainer** gives final provenance approval. A record is not final until the
  *Approved by* column is filled in by the maintainer.

### 3. Captured protocol traffic as test fixtures

Independently captured traffic between a host and a printer may be committed as a test
fixture when all of the following are documented alongside it (in this file and/or a sidecar
file next to the fixture):

| Field | Required content |
|---|---|
| Origin | Who captured it and when |
| Capture method | Tool and set-up (e.g. USB or network capture), and what produced the traffic |
| Applicable rights | Why the project may redistribute the captured bytes |
| Printer model | Exact model |
| Firmware | Firmware version, or "unknown" with the reason |
| Content | Description of the printed content, confirming it is a synthetic test pattern |

Captured fixtures must not contain:

- sensitive information (personal data, real addresses, credentials, network identifiers that
  identify a private installation, or real label contents);
- proprietary driver binaries, or extracted fragments of them.

Fixtures derived by hand from manufacturer documentation remain the preferred source;
captures supplement them, for example to confirm real device behaviour.

### 4. `brother-ql-next` as a black-box compatibility reference

Approved by the project maintainer on 2026-12-04 (issue #3, decisions D-Q01 and D-Q05 in
[tusj-compatibility.md](archive/tusj-compatibility.md#14-maintainer-decisions-2026-12-04)).

The installed `brother-ql-next` package (GPL-3.0-only) may be used as a black box, only through
the public calls Tusj makes, to establish **what existing Tusj users see and get**:

- the model and media identifier *strings* it offers;
- input/output behaviour, observed only by comparing whether different inputs give identical
  output (for example the threshold behaviour).

Not permitted: opening or reading the package's source, internal definition tables or
technical specification tables; decoding its output to learn protocol details; committing its
output as fixtures or expected values; and copying, translating or modelling implementation
logic on it. Every implementation specification comes from manufacturer documentation (#4).
Black-box work runs in an isolated environment outside the repository. Its scripts are
temporary and not committed. Each use is recorded under *Records* with the package version.

### 5. Manufacturer protocol documentation for functional interfaces

Approved by the project maintainer on 2026-12-05 (issue #4; resolves PV-01 to PV-04).

Prent may implement functional printer interfaces independently, using publicly available
manufacturer protocol documentation. The approval covers:

- functional protocol specifications;
- command values and status codes;
- technical dimensions and parameters;
- factual specification tables that Prent structures independently;
- protocol test fixtures that Prent generates independently.

Still not permitted: reproducing the manufacturer's manuals, illustrations, screenshots,
extensive explanatory text or proprietary implementation code.

**Expression and function.** This decision rests on the distinction between copyright
protection of *expressive* material and independent implementation of *functional interfaces*.
A manual's wording, layout, figures, examples and selection and arrangement of material are
expression, and Prent does not copy them. The commands a printer accepts, the codes it returns
and its physical parameters are the functional interface needed for interoperability, and
Prent implements them independently, structured and worded in its own way. The maintainer
cites the Court of Justice of the European Union judgment in case C-406/10 (*SAS Institute*) as
relevant background: <https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex%3A62010CJ0406_SUM>.
That page could not be retrieved during issue #4 (empty HTTP 202 response, 2026-12-05). Its
holdings are therefore not summarised here and are not relied on beyond the maintainer's
citation.

**Residual risk, accepted.** Brother's documents carry contractual conditions of use (the
*Condition of Use*, limited to one's own use of one's own printer, and the V6 notice against
reproduction without prior approval). How those conditions apply to an independently
distributed SDK remains **uncertain**. The maintainer accepts this residual project risk and does
not treat it as an implementation blocker. Brother has **not** licensed or endorsed Prent, and
no formal legal clearance has been obtained. Prent documentation must not claim either.

Consequences:

- Manufacturer-derived functional values may be used in Prent code, data and fixtures, with a
  reference ID and page in `protocol-references.md` or `docs/protocols/`.
- `docs/` stays in the sdist. Independently written technical documentation is not removed or
  excluded because it contains functional specifications.
- The manufacturer PDFs are not committed or mirrored.
- Values are described as "according to Brother's reference *X*", never as certified or
  endorsed (PV-04).

### 6. Reviewed external implementations as technical references

Approved by the project maintainer; recorded 2026-12-06 (issue #25). Proposed during the
review of `thermal-label/brother-ql` and amended by the maintainer.

A **permissively licensed** external implementation (MIT, BSD, Apache-2.0, ISC or similar) may
be used as a technical reference once a **provenance review** is recorded under *Records*. The
review pins the source to a commit SHA, records its licence and copyright notices, and traces
where its technical tables and protocol choices come from.

Two kinds of external evidence, each with its own tag:

- **[E] external implementation reference:** what a reviewed implementation does or documents
  (for example its command sequence, or how it interprets a manufacturer table).
- **[X] external hardware observation:** what the project or its users report seeing on a
  physical printer (issue reports, bench notes).

Permitted:

- Consulting [E] and [X] to find questions, compare interpretations of the manufacturer
  documentation, check Prent's own derivations and choose which hardware tests to run.
- Letting **corroborated** external evidence inform a **provisional** decision. Corroborated
  means it agrees with at least one independent source: Brother documentation [M], a Prent
  derivation [D], a Prent hardware observation [H], or another external source with separate
  provenance. A provisional decision is labelled as such and names its [E]/[X] evidence.

Not permitted:

- Copying, translating, mechanically restructuring or modelling Prent code on the external
  code, and copying its tables, test vectors, fixtures or encoded output into Prent.
  Incorporating any external code needs a separate approved assessment (AGENTS.md §3).
- Treating [E] or [X] as hardware verification. Support levels such as *Tested on hardware*
  need Prent's own [H] records (hardware-verification.md). [E] and [X] never override [M] or
  [H]; a conflict is recorded, not resolved by choosing a side.
- Using as [E] any part that a review traces to GPL or LGPL code, or whose origin is unknown.
  Such parts may at most be recorded as [X] observations, under the limits of decision 4.

Source-specific restrictions recorded in a review stay in force. **`thermal-label/brother-ql`**
(review of 2026-12-06): several of its tables and protocol choices are documented as taken from
or checked against GPL-3.0 and LGPL-2.1 implementations, and one attribution was removed. Its
code, tables and protocol choices are therefore **not** usable as [E]. Only its users' and
maintainer's hardware reports are kept, as [X], and they are not authoritative.

## Provenance history for v0.1.0

The following chronological entries preserve the scope of each review at the time it was recorded. Older artifact paths in the provenance records refer to the reviewed revisions.

The repository contains only original project scaffolding written for Prent: packaging
configuration, CI configuration, documentation and a package-level smoke test. No printer
protocol code, protocol data, fixtures or third-party code is included. No runtime
dependencies are declared. `uv.lock` pins development tools only; none of them is distributed
in the sdist or wheel.

Since issue #4, `docs/protocols/brother/` contains Prent's own technical summaries of Brother's
raster command references. It includes factual values (command bytes, dot counts, USB
identifiers) with page references. It contains no copied text, tables, figures or PDFs. Its
record below was approved on 2026-12-05 under approved decision 5. No runtime code uses these
values yet.

Since issue #7, `src/prent/core/` contains the protocol-independent domain model. It is
original code written for Prent from the requirements in AGENTS.md, `docs/tusj-compatibility.md`
and the maintainer decisions recorded there and in `docs/protocols/brother/findings.md`. It
contains no protocol code, no manufacturer values and no third-party code. Its unit tests use
a few identifier strings (decision 1) and dot counts from the Brother summaries (for example
696, 150, 11811) as illustrative inputs only, under decision 5. The threshold tests derive
their expected results from the documented rule *L*/255 < τ (D-Q05, D-T180), not from
`brother-ql-next` output.

Since issue #9, `src/prent/core/` also contains the driver contract, the driver registry and
the `Printer` facade. They are original code written for Prent from AGENTS.md, the issue and
architecture decisions 20 to 32. They contain no protocol code and no manufacturer values. The
entry-point mechanism uses the standard library's `importlib.metadata`. The fake drivers in
`tests/support/fake_drivers.py` use fictional model identifiers (`FX-100`, `FX-200`) and
fictional capabilities. Their media identifiers and dot counts reuse a few illustrative values
from the Brother summaries (for example `62`, 696, 271) as test inputs only, under decision 5.
They encode no printer protocol and make no claim about any real printer.

Since issue #11, `src/prent/transports/` contains the transport contract, connection parsing,
job transmission tracking and the mock transport. They are original code written for Prent from
AGENTS.md, the issue and architecture decisions 33 to 40. They contain no protocol code and no
manufacturer values. The accepted connection forms come from the requirements in
`docs/tusj-compatibility.md` §3.4 (TC-CN-01 to TC-CN-04, TC-CN-14), checked against Tusj's own
MIT-licensed validation at the approved revision `release/v0.4.0` `8c04d1f`
(`backend/printers.py`), which is covered by the existing Tusj record below. No code was copied:
Prent's parser is written independently and deliberately rejects three lenient cases
(decision 38, D11-STRICT). Port 9100 is a compatibility default (D4-9100). The fake submission in
`tests/support/transport_drivers.py` uses a fictional four-byte reply and encodes no printer
protocol.

Since issue #15, `src/prent/transports/device_file.py` contains the Linux device-file transport.
It is original code written for Prent from AGENTS.md, the issue, the approved decision 42 and
the documented behaviour of Python's `os` and `select` modules and of POSIX `open`, `write`,
`poll` and `close` (non-blocking writes, `EAGAIN`, partial counts). No kernel driver source and no
third-party printing library was consulted or copied, and it contains no protocol code and no
manufacturer values. Claims about the `usblp` driver are stated as unverified. Its Linux tests use
a local named pipe, not captured printer traffic.

Since issue #17, `src/prent/transports/usb.py` contains the USB transport. It is original code
written for Prent from AGENTS.md, the issue, the maintainer's normative requirements (decisions
43 and 44), the USB Printer Class definition `USBIF-PRINT-11` (class, subclass and protocol
codes and endpoint requirements only; see [protocol-references.md](reference/protocol-references.md#usb))
and the public API of PyUSB 1.3.1. PyUSB is a BSD-3-Clause dependency that Prent calls; its
source was read only to confirm call signatures, exception classes and documented behaviour
(for example that `get_string(device, 0)` returns `None` without device traffic, that an
unsupported kernel-driver call raises `NotImplementedError`, that `USBTimeoutError` subclasses
`USBError`, and that `Device.write` assumes alternate setting 0 unless one is selected). No
PyUSB code was copied, translated or used as a template, and no printer library (GPL or
otherwise) was consulted. The transport contains no protocol code and no manufacturer values.
Its tests use fake PyUSB objects with fictional IDs (`0x1234:0xabcd`) and endpoint numbers, not
captured traffic.

Since issue #19, `src/prent/drivers/brother_ql_raster/` contains the Brother QL raster model and
media catalogue. It is original code written for Prent from the issue's normative requirements
(D19-SCOPE to D19-GEO) and the approved Brother summaries in `docs/protocols/brother/`. Its
manufacturer values (dot counts, pin layouts, length limits, margin ranges and capability
states for QL-700 and QL-820NWB with seven media) are functional values under decision 5; every
value cites its reference and page. Its identifier strings come from the approved inventory
under decisions 1 and 4. No GPL printer library, table or output was consulted, and it contains
no encoder, status decoder or other protocol code.

Issue #29 extended the catalogue to 12 models and 25 media. The added values (pin layouts,
sizes, offsets, length limits, command applicability and capability states for QL-550, QL-570,
QL-580N, QL-650TD, QL-800, QL-810W, QL-1050, QL-1060N, QL-1100 and QL-1110NWB) come from the
same approved Brother summaries, under decision 5, each citing its reference and page, except
the raster geometry of seven media where the maintainer's decision D29-OEM gives precedence to
the consistent output of the official drivers in the black-box dataset `PRENT-LAB-BB1`
(BR-C02, BR-C04, BR-C22 to BR-C25). Those values are observed dot counts and pin offsets [B],
not driver code; the conflicting documented values are preserved in
`docs/protocols/brother/models-and-media.md` §6 and §9.4 and in `findings.md`. Otherwise the
dataset was used only to test the implemented values. It contains no driver code. The [PV-05 review](#pv-05--brother-linux-driver-observations) records the later licence investigation. No GPL printer library, table or output was consulted.

Since issue #21, `src/prent/imaging.py` and `src/prent/drivers/brother_ql_raster/preparation.py`
contain monochrome image preparation and Brother geometry validation. They are original code
written for Prent from the maintainer's normative requirements for #21 (architecture decisions
48 and 49), the approved threshold decisions (D-Q05, D-Q17, D-T180, decision 16) and the
catalogue's documented dot values. They call Pillow's public API only (see *Runtime
dependencies*); no Pillow code is copied. No GPL printer library, its source, tables or output
was consulted, and no fixture comes from one. Test images are generated by the tests; expected
values are derived by hand from the documented threshold rule (the first white grey level per
threshold) and from the exact result of compositing black over white (255 − alpha). The
preparation contains no raster encoding, byte order or other protocol code.

Issue #35 extends `job.py` for die-cut and round labels from the same summaries
(raster-protocol.md §2 and §9, models-and-media.md §6.3 and §6.4, status-and-transports.md
§1.3), with the derived framing P35-DIE recorded in findings.md. Two values come from official
Brother driver output [B] under the maintainer decisions D35-FEED and D35-LEN: `ESC i d` 0 on
fixed-length pages for QL-550, QL-570, QL-580N and QL-700 (50 observations), and the `ESC i z`
sizes 102 × 152 (QL-1050, QL-1060N) and 60 × 86 (QL-1100, QL-1110NWB). Under D35-W104 the
same captures also confirm the existing 103 mm width: `103X1` as 104 × 0 and `103x164` as
104 × 164 in all eight captures (QL-1050, QL-1060N, QL-1100, QL-1110NWB), which changed no code
or support decision. The laboratory read
them from the existing `PRENT-LAB-BB1` captures and the maintainer reported them on PR #36. They
are factual protocol values, entered as Prent's own data with a source comment. No capture,
driver code or other driver output is committed, and `observations.json` is unchanged. No PDF
was re-read, no GPL printer library or its output was consulted, and the die-cut control bytes
in the tests were typed by hand. These values are used as factual interoperability observations, like the raster geometry
of issue #29. See the [PV-05 review](#pv-05--brother-linux-driver-observations).

Issue #37 extends `job.py` to multi-page jobs and copies, and `commands.py` with `0C`, from
the same summaries (raster-protocol.md §1, §2, §6, §8 and §9: parts 2–4 repeat per page, n9 of
`ESC i z`, `0C` and `1A`; no native copy count), with the derived framing P37-PAGE recorded in
findings.md and the copy rule D27-COPY. The page sequences of the reviewed black-box fixture
(54 [B] observations, unchanged) are used as regression checks of the page order only; no
control code, capture or driver output was added or consulted for it, and no laboratory
experiment was run. The test parser in `tests/support/brother_ql_job_parser.py` was written
separately from the command lengths in raster-protocol.md, and the expected multi-page bytes in
the tests were typed by hand. No GPL printer library, its source or output was consulted.

Issue #39 sets the print-quality priority flag (`40h` of `ESC i z` n1) from the same summaries
(raster-protocol.md §2: V6 p.20, QL800 p.36, QL1100 p.37), with the derived rule P39-QUAL
recorded in findings.md. The 36 `quality` observations of the reviewed black-box fixture
(unchanged) are used as regression checks that the raster is unchanged. The flag values `86h`
(speed) and `C6h` (quality) on continuous media were reported by the maintainer from the
laboratory's existing captures with the issue #39 assignment; they are factual protocol values,
consistent with the documented flag, and are used only as expected test values. No capture,
driver code or other driver output is committed, no laboratory experiment was run, no PDF was
re-read, and no GPL printer library, its source or output was consulted. The expected bytes in
the tests were typed by hand.

Since issue #33 it also contains `compression.py`, a PackBits encoder written for Prent from
the run rules summarised in raster-protocol.md §4.1 (Brother's references, decision 5). PackBits
is a long-published, generic run-length scheme; no implementation of it, GPL or otherwise, was
consulted or copied. The test decoder in `tests/support/packbits_decoder.py` was written
separately from the same rules, and the expected bytes in the tests were worked out by hand.

Since issue #23, `src/prent/drivers/brother_ql_raster/` also contains `commands.py`,
`raster.py`, `job.py` and `diagnostics.py`: uncompressed raster encoding and the BR-HW01
diagnostic patterns. They are original code written for Prent from the maintainer's
requirements for #23 and the approved Brother summaries in `docs/protocols/brother/`
(raster-protocol.md §1–§4, §6, §9; models-and-media.md §6.2; status-and-transports.md §1.3).
Command bytes, the invalidate counts and the per-model command applicability are functional
values under decision 5, each citing its reference and page in a source comment. No
manufacturer PDF was re-read for this issue, and no figure, example sequence or table from the
references is reproduced. The orientation hypotheses and the two test patterns (frame, chiral
"F", byte blocks, ruler, combs, hatch) are Prent's own design. Test expectations were worked
out by hand from the documented pin tables and command values, not from any printer library,
its output or captured traffic. No GPL implementation (`brother_ql`, `brother-ql-next`,
`ohbrother` or any other), its data tables or its encoded output was opened or consulted.
Provisional values are labelled in findings.md (P23-ORI to P23-DIE); BR-C11 and BR-HW01 stay
open.

Since issue #27, `tests/fixtures/brother_ql/blackbox/observations.json` holds the black-box
reference dataset `PRENT-LAB-BB1`: 624 observations [B] of what 12 official Brother Linux
driver sets emit, exported by the maintainer's private laboratory `prent-lab`. Only derived
values are committed: dot counts, bit positions, short labels and SHA-256 digests. No raw
capture, command stream, driver binary or extracted driver code is in the repository, and the
laboratory is not kept in Git. The dataset is test evidence only: no runtime code uses it, and
it makes no model, media or option supported. Its review is
[protocols/brother/blackbox-reference.md](archive/brother-ql/blackbox-reference.md); its fixture
record (decision 3) is `tests/fixtures/brother_ql/blackbox/README.md`. The test support code
that reads it (`tests/support/brother_ql_blackbox.py`, `tests/protocol/test_brother_ql_blackbox.py`)
is original code written for Prent; its documented values restate the approved summaries in
`docs/protocols/brother/` under decision 5.

## Records

Add one row per external source that influenced code, data or fixtures.

| Date | Artefact in Prent | Source | Licence / terms | How it was used | Initial review | Approved by |
|---|---|---|---|---|---|---|
| 2026-12-04 | `docs/tusj-compatibility.md` (requirements only; no code, data or fixtures) | Tusj source, docs and tests at `release/v0.4.0` `8c04d1f` and `main` `06f75a5` (`github.com/eiaro/tusj`) | MIT (Tusj's own code) | Read to establish what Tusj requires: identifiers it references, URI forms, call parameters, preview geometry and error semantics. `brother-ql-next` itself was not inspected. A few numeric assertions from Tusj's tests are recorded as regression observations only, explicitly not as specifications (see that document, §1.3 and §5.4) | Agent, 2026-12-04 | Project maintainer, 2026-12-04. Scope: reading Tusj's MIT source, docs and tests at the listed revisions to derive compatibility requirements, and recording Tusj's own test assertions as regression observations, not specifications. It does not cover any Prent code, data or fixtures |
| 2026-12-04 | `docs/tusj-compatibility.md` §3.5 (identifier inventory) and §5.5 (threshold observations); no code, data or fixtures | Installed `brother-ql-next` 0.12.0 from PyPI, with Pillow 10.4.0 and Python 3.12, in an isolated environment outside the repository | GPL-3.0-only | Black box under approved decision 4. `ModelsManager().iter_elements()` / `LabelsManager().iter_elements()` → `identifier` strings only (19 models, 28 media). Public `convert()` with Tusj's arguments on synthetic grey, gradient, anti-aliased text, colour and RGBA images; outputs compared for equality only, never decoded or kept. Package source not opened. Temporary scripts not committed | Agent, 2026-12-04 | Project maintainer, 2026-12-04 (procedure: D-Q01, D-Q05; results: D-BB, with PR #5). Scope: the 19 model and 28 media identifier strings as compatibility targets only, and the threshold observations in §5.5 as compatibility requirements. It does not approve any specification value, implementation logic or fixture derived from the package |
| 2026-12-05 | `docs/protocols/brother/*`, `docs/protocol-references.md` (Brother section), `docs/tusj-compatibility.md` §9 and §12; documentation only, no code, data files or fixtures | Brother raster command references `BRO-QL-V6` (6.0), `BRO-QL600-R102` (1.02), `BRO-QL800-R101` (1.01), `BRO-QL1100-R100` (1.00), downloaded 2026-12-05 from `download.brother.com` (URLs and SHA-256 in [protocol-references.md](reference/protocol-references.md#brother-ql)). Future references `BRO-QL820-ESCP101`, `BRO-QL820-PTT102`, `BRO-TD4-R103`: cover, copyright and terms pages only. Brother support page for the QL-1110NWB and a Brother-domain web search (for the `QL-1100NWB` question only) | © Brother Industries. V6: no reproduction in part or in full without prior approval. Others: *Condition of Use*, use and reproduction only as needed for one's own use of one's own printer, no modification, translation, adaptation or redistribution. See PV-01 to PV-04 | Read in full with `pdftotext` outside the repository. Findings rewritten in Prent's own words and re-organised per identifier and head family, with page references. Factual values recorded: command bytes, dot counts, pin offsets, status codes, USB IDs. No text, tables, figures, examples or flow charts reproduced; no PDFs committed. Arithmetic consistency checks done with a temporary uncommitted script. No GPL implementation, table or output consulted; `brother-ql-next` identifier strings used only as the list of names to map (decision 4, D-IDS) | Agent, 2026-12-05. Initial view: independent summaries of factual protocol information; usage-condition questions PV-01 to PV-04 raised | Project maintainer, 2026-12-05 (approved decision 5). Scope: independent functional specifications, command values, status codes, dimensions and parameters, and independently structured tables, for use in documentation, code and independently generated fixtures. The residual contractual uncertainty is accepted as project risk. This is not a Brother licence or legal clearance |
| 2026-12-05 | `docs/protocols/brother/*` (supplementary facts: DK-22251, two-colour models, Editor Lite, QL-820NWB specifications) | Brother support pages: QL-800 consumables list (`colist.aspx?…prod=lpql800euk`), FAQ `faqp00100320_000` (QL-820NWB, dated 18/03/2026), FAQ `faqp00000659_005` (QL-700, dated 13/11/2020), QL-820NWB specifications (`spec.aspx?…prod=lpql820nwbeas`), all read 2026-12-05 (full URLs in [protocol-references.md](reference/protocol-references.md#supplementary-manufacturer-sources)) | © Brother Industries; public web pages | Read once; short factual points recorded in Prent's own words. No text, images or tables reproduced | Agent, 2026-12-05 | Project maintainer, 2026-12-05 (requested in the issue #4 decisions; approved decision 5) |
| 2026-12-05 | `src/prent/transports/usb.py`, `tests/unit/test_transport_usb.py`, `docs/transport-development.md` (USB section), `docs/protocol-references.md` (USB) | USB-IF *Device Class Definition for Printing Devices* 1.1 (`USBIF-PRINT-11`, SHA-256 in protocol-references.md), downloaded 2026-12-05 and read with `pdftotext` outside the repository; PyUSB 1.3.1 wheel from PyPI, unpacked outside the repository | USB-IF specification (not committed, nothing reproduced); PyUSB: BSD-3-Clause | Specification: interface class, subclass and protocol codes and bulk-endpoint requirements, restated in Prent's own words. PyUSB: `usb/core.py`, `usb/util.py` and `usb/backend/libusb1.py` read to confirm the API and exception behaviour the transport relies on; nothing copied | Agent, 2026-12-05 | Project maintainer, 2026-12-05 (decision D19-PV, issue #19). Scope: the USB-IF Printer Class 1.1 values and the PyUSB API review as recorded here |
| 2026-12-05 | `src/prent/drivers/brother_ql_raster/` (model and media catalogue: identifier inventory, physical media, dot geometry, model capabilities and protocol parameters), `tests/unit/test_brother_ql_raster_*.py` (catalogue tests) | The approved Brother summaries in `docs/protocols/brother/` (models-and-media.md §2–§6, raster-protocol.md §4–§6, status-and-transports.md §1, findings.md), which cite `BRO-QL-V6` and `BRO-QL800-R101` by section and page, and `BRO-WEB-QL820NWB-SPEC` (cutter). Identifier names from the approved inventory (tusj-compatibility.md §3.5) | Functional values under approved decision 5; identifier names under approved decisions 1 and 4 | Factual values (dot counts, pin layouts, length limits, margin ranges, capability states, per-model media dispositions) entered as Prent's own data structures, each with its reference and page in a source comment. No manufacturer PDF was re-read for this issue and none is committed; no text, table layout or figure is reproduced. Unresolved items stay unresolved (`Unresolved`, BR-C03, BR-C07). No GPL implementation, table or output was consulted. Test expectations were typed from the same Prent summaries, not from any printer library | Agent, 2026-12-05 | Project maintainer, 2026-12-05 (issue #21). Scope: the catalogue's functional values and identifier names as recorded here |
| 2026-12-05 | `src/prent/imaging.py`, `src/prent/drivers/brother_ql_raster/preparation.py`, `tests/unit/test_imaging.py`, `tests/unit/test_brother_ql_raster_preparation.py` | Pillow's public `PIL.Image` API (`Image`, `new`, `convert`, `alpha_composite`, `point`, `paste`, `copy`, `has_transparency_data`, `n_frames`, `info`, `mode`, `size`, `tobytes`, `frombytes`, `merge`, `putpalette`); Pillow 13.0.0 and 10.4.0 wheels from PyPI, licence file and metadata read; the catalogue's documented dot values (previous row) | Pillow: MIT-CMU (13.0.0 `License-Expression`; 10.4.0 declares the equivalent HPND classifier) | Called, not copied. The API usage follows Pillow's documented behaviour (the documented `"L"` conversion, D-Q17; `point` with a lookup table to mode `"1"`; `alpha_composite`). The agent did not re-read Pillow's documentation pages during this issue; every behaviour relied on was confirmed with temporary, uncommitted experiments against Pillow 13.0.0 and by the committed tests, which also run against Pillow 10.4.0. Pillow's source was not read. No GPL printer implementation, output or fixture was consulted | Agent, 2026-12-05 | Project maintainer, 2026-12-05 (PR #22 review). Scope: the Pillow API use and dependency review as recorded here |
| 2026-12-05 | `src/prent/drivers/brother_ql_raster/commands.py`, `raster.py`, `job.py`, `diagnostics.py`, the `RasterCommandSet` values in `models.py`; `tests/unit/test_brother_ql_raster_commands.py`, `_raster.py`, `_job.py`, `_diagnostics.py` | The approved Brother summaries in `docs/protocols/brother/` (raster-protocol.md §1–§4, §6, §9; models-and-media.md §6.2; status-and-transports.md §1.3), which cite `BRO-QL-V6` and `BRO-QL800-R101` by section and page; the previous rows for the catalogue and preparation | Functional values under approved decision 5 | Command bytes, invalidate counts, command applicability per model and the uncompressed line length entered as Prent's own code with source comments. Test patterns and orientation hypotheses designed for Prent; expected bytes derived by hand from the documented pin tables. No PDF re-read, nothing reproduced; no GPL implementation, table, output or capture consulted. Provisional choices recorded as P23-ORI to P23-DIE, not as facts | Agent, 2026-12-05 | Project maintainer, 2026-12-05 (approved at the start of issue #25) |
| 2026-12-05 | `src/prent/drivers/brother_ql_raster/commands.py` (`select_no_compression`), `job.py`, the `select_compression` values in `models.py`; `tests/unit/test_brother_ql_raster_commands.py`, `_job.py`, `_diagnostics.py`; findings.md P25-CMP, raster-protocol.md §9 | `BRO-QL800-R101` 1.01, re-downloaded 2026-12-05 from Brother's URL in protocol-references.md into a scratch directory outside the repository; SHA-256 matched the recorded `66c4949f…fefbf`. Text extracted locally with `pdftotext` (layout mode). Read: §2.1 p.5–6 (job structure), §2.2.3 p.12 (sample description), `ESC @` p.28, `ESC i a`/`ESC i !` p.29, `M` p.33. The existing summary for V6 (QL-700) | Functional values under approved decision 5 | Established that `M` marks no default and that `ESC @` is not documented to reset compression; added the documented value `M 00` as Prent's own code with a source comment. Nothing reproduced beyond the command bytes and short quoted phrases; the PDF is not committed. No GPL implementation, table, output or capture consulted | Agent, 2026-12-05 | Project maintainer, 2026-12-06 (issue #25) |
| 2026-12-06 | `tests/fixtures/brother_ql/blackbox/observations.json` and its README; `tests/support/brother_ql_blackbox.py`, `tests/protocol/test_brother_ql_blackbox.py`; `docs/protocols/brother/blackbox-reference.md` and the [B] notes in `docs/` | `PRENT-LAB-BB1`: export of the maintainer's private laboratory `prent-lab` (`make reference` → `exports/prent-ci/observations.json`, schema 1, SHA-256 `69b4b235…8032fddf`), observing 12 official Brother Linux driver sets with synthetic inputs | Measurements by the project. The licence terms of the observed driver packages are not recorded in this repository (PV-05) | Committed as received: dot counts, bit positions, labels and digests only, checked by a strict loader. Every observation reviewed against the approved summaries; dispositions and conflicts recorded as [B], never as [M] or [H]. No capture, command stream or driver material opened by the agent or committed; no GPL implementation, table or output consulted | Agent, 2026-12-06 | **Approved** by the maintainer, 2026-12-06 (BR-Q21, D27-BB). The licence review was pending at the time. See the [later PV-05 decision](#pv-05--brother-linux-driver-observations) |
| 2026-12-06 | `docs/hardware-verification.md` (Results so far, [X] paragraph), `docs/protocols/brother/findings.md` D25-ORI; documentation only, no code, data or fixtures | `thermal-label/brother-ql` at `9179984d15a7a3189231de01b1b972fa24da7eec` (issues #1, #2, #6, #10; PRs #3, #5; commits `c962258f39`, `69f9bdc31e`) and `thermal-label/harness` at `a0602a151a588391bb9f89a02f6616b128454712`, read in a scratch directory outside the repository | brother-ql: MIT (© 2026 Mannes Brak). harness: no licence. Its tables and several protocol choices are documented as taken from or checked against `pklaus/brother_ql` (GPL-3.0), `fuzeman/brother-label` (GPL-3.0) and `nbuchwitz/ptouch` (LGPL-2.1); one `brother_ql` attribution was removed in `69f9bdc31e` | Provenance review, and the reported hardware observations recorded as [X] (external, not authoritative). Encoder code was read only to establish what its reports mean (which data byte its "left" margin is). No code, table, test vector or output copied, translated or used to choose a value | Agent, 2026-12-06 | Project maintainer, 2026-12-06 (issue #25: reports kept as [X]; restrictions under decision 6) |
| 2026-12-07 | `src/prent/drivers/brother_ql_raster/models.py` (`die_cut_margin_dots` 0 on QL-550, QL-570, QL-580N, QL-700), `job.py` (nominal `ESC i z` sizes), `tests/unit/test_brother_ql_raster_die_cut.py`; `docs/protocols/brother/findings.md` D35-FEED and D35-LEN, `blackbox-reference.md` §16 | `PRENT-LAB-BB1` captures (official Brother Linux driver output), inspected by the laboratory for `ESC i d` on fixed-length pages (QL-550 12, QL-570 12, QL-580N 12, QL-700 14 observations, all 0) and `ESC i z` for `102x152` on QL-1050/1060N (102 × 152) and `60x86` on QL-1100/1110NWB (60 × 86); reported by the maintainer on PR #36 | Driver package licences pending review at the time. See the [later PV-05 decision](#pv-05--brother-linux-driver-observations). Factual protocol values only | Values entered as Prent's own data with source comments; no capture, driver code or output committed; `observations.json` unchanged. 103 mm print information: width 104 (QL1100's example [M]) confirmed by eight captures [B], `103X1` 104 × 0 and `103x164` 104 × 164 on QL-1050, QL-1060N, QL-1100 and QL-1110NWB (D35-W104), no code change | Agent, 2026-12-07 | Project maintainer, 2026-12-07 (decisions D35-FEED, D35-LEN, D35-W104 on PR #36) |
| 2026-12-07 | `tests/fixtures/brother_ql/status/ql700_usb_2026-12-07.json` and its README; `tests/support/brother_ql_status_captures.py`; the issue #46 tests in `tests/unit/test_brother_ql_raster_status.py` and `tests/integration/test_brother_ql_status.py`; `docs/hardware-verification.md` (QL-700 status observations) | Four 32-byte status packets captured by the maintainer from their own QL-700 (serial `000A6G808554`) over USB on 2026-12-07, with the hardware suite's recording transport at commit `47f9eb85eada` (Raspberry Pi, Linux ARM64, PyUSB 1.3.1), in reply to Prent's `ESC i S` and after a Prent test job | Factual device output of the project's own printer; no Brother text, software or other copyrighted material, and no label contents | Committed byte for byte as hex, with the fixture record required by §3 in the fixture's README. Used as regression fixtures and as [H] observations; firmware and roll product code not recorded | Agent, 2026-12-07 | Project maintainer, 2026-12-07 (supplied the captures for PR #50, issue #46) |

## Runtime dependencies for v0.1.0

Installed with Prent, not distributed in its wheel or sdist. Prent bundles no third-party code,
so no third-party notice is shipped.

| Package | Licence | Kind | Use | Review |
|---|---|---|---|---|
| Pillow (`pillow>=10.4.0`) | MIT-CMU (HPND) | optional extra `image` | Image input and monochrome conversion (issue #21, decision 48) | Technical justification and approval: AGENTS.md §16 names Pillow as the preferred image dependency; the maintainer's normative requirements for #21 make it the optional `image` extra with floor 10.4.0, the version Tusj pins (TC-PK-03). Licence: MIT-CMU, a permissive notice-preserving licence compatible with MIT; Prent does not redistribute Pillow or its bundled native libraries, which carry their own notices in Pillow's wheels. Maintenance: actively maintained; 13.0.0 was the newest release resolved on 2026-12-05 (`Requires-Python >=3.11`), and 10.4.0 supports Python 3.8–3.13. Compatibility: binary wheels for Linux amd64/arm64, Windows and macOS; imported lazily, so the base installation needs no Pillow. Prent avoids APIs deprecated in 13.0.0 (for example `getdata`). Approved by the project maintainer, 2026-12-05 (issue #21 requirements) |
| PyUSB (`pyusb>=1.2.1`) | BSD-3-Clause | optional extra `usb` | USB transport (issue #17, decision 44) | Technical justification and approval: maintainer's normative requirements for #17 (AGENTS.md §16 names PyUSB as the preferred USB dependency). Licence: BSD-3-Clause, compatible with MIT; Prent does not redistribute it. Maintenance: 1.3.1 was the newest release on PyPI on 2026-12-05; pure Python, `Requires-Python >=3.9`. Compatibility: needs a native backend (libusb 1.0 preferred) installed by the operator; imported lazily, so the base installation needs neither. Approved by the project maintainer, 2026-12-05 (D19-PV) |

## Build and development tools for v0.1.0

These are used to develop Prent and are not distributed with it. Exact versions are pinned in
`uv.lock`.

| Tool | Licence | Use |
|---|---|---|
| uv | MIT or Apache-2.0 | environment and lockfile management |
| Hatchling | MIT | build backend |
| pytest | MIT | tests |
| Ruff | MIT | lint and format |
| mypy | MIT | type checking |
| PyUSB | BSD-3-Clause | in the `dev` group so that tests check the real PyUSB API (no device access) |
| Pillow | MIT-CMU | in the `dev` group so that tests use the real Pillow API on synthetic images |

## Open questions

Record open uncertainties and the maintainer’s dispositions here.
### PV-05 — Brother Linux driver observations

**Investigation complete. Residual risk accepted by the maintainer. PV-05 is no longer a
v0.1.0 release blocker.** The maintainer approves retaining the factual
`PRENT-LAB-BB1` fixture and its dependent regression tests. This is a project
risk-acceptance decision. Prent claims neither legal compliance nor Brother endorsement.

The review inspected the original archives in the private `prent-lab` environment.
The SHA-256 of each of the 18 i386 Debian packages matched `environment/installation.json`,
which records 12 printer queues. The lab's `exports/prent-ci/observations.json`
matched the committed [black-box fixture](../tests/fixtures/brother_ql/blackbox/observations.json)
at SHA-256 `69b4b23557b8cabd015fd93c70d1c5669c168b43cf2f57ccfdb425318032fddf`.
The 624 records contain factual measurements, classifications, sequence labels
and hashes. They contain no driver code, raw command streams, raster payloads or
capture files. See the [dataset review](archive/brother-ql/blackbox-reference.md)
for how the observations were produced.

#### Licence findings

| Scope and source | Evidence and limits |
|---|---|
| Six combined `pdrv` packages | All six contain identical copies of each language file, `LICENSE_ENG.txt` and `LICENSE_JPN.txt`, under `/opt/brother/PTouch/<model>/`. The Brother agreement governs use, retains copyright, grants reproduction, distribution and modification rights, and disclaims warranties and an obligation to provide source for the Brother-licensed portion. It separately applies GPLv2 to covered programs in `cupswrapper`. The closed raster encoder and the GPL-marked scripts are distinct components. |
| Six legacy LPR packages | The packages carry Brother copyright notices and contain closed raster and helper binaries alongside GPL-marked scripts. They contain no standalone Brother agreement. The current English download pages for all six point to the same [Brother LPR agreement](https://support.brother.com/g/s/agreement/English_lpr/agree.html), with the general Brother grant described above and without the combined package's wrapper clause. The original download terms and assent records are absent from the lab evidence. |
| GPL-marked wrapper, setup, filter and conversion scripts | The file headers grant GPLv2 or later. The combined packages embed GPLv2. The split packages have headers and no standalone GPL text. The current legacy wrapper download pages point to [Brother's GPLv2 download agreement](https://support.brother.com/g/s/agreement/English_gpl/agree.html). GPLv2 §0 leaves execution unrestricted and applies to output only if its contents constitute a work based on the program. Package-level GPL labels do not settle the component-level licensing of opaque helpers such as the legacy `brcupsconfpt1`. |
| Installation materials | Debian control metadata and maintainer scripts were inspected. The QL-1050 and QL-1060N outer bundle readmes give installation instructions and reserve Brother copyright in the special versions. They do not supply separate analysis or publication terms. Brother's public pages distinguish the [LPR download](https://support.brother.com/g/b/downloadend.aspx?c=us_ot&dlang=true&dlid=dlfp100594_000&flang=178&lang=en&os=130&prod=lpql1050eus&type3=590) and [wrapper download](https://support.brother.com/g/b/downloadend.aspx?c=us_ot&dlang=true&dlid=dlfp100596_000&flang=178&lang=en&os=130&prod=lpql1050eus&type3=592). |

The review found no express restriction on observing driver output, analysing it,
reverse engineering, or publishing independently recorded functional observations
in the reviewed Brother terms. Software redistribution conditions alone do not
establish a restriction on the contents of this fixture. The maintainer accepts
the uncertainty about contemporaneous legacy download terms and component-level
licensing of opaque helpers. The original archives and licence materials remain in
the private laboratory.

#### Reviewed package identities

Versions are from Debian control metadata. The QL-1050 and QL-1060N wrapper hashes
identify the inner Debian packages in the installation record.

| Package | Version | SHA-256 |
|---|---|---|
| `ql550lpr` | `1.0.1` | `741964f85215a1d52bffa904b2df4b5be5132933a8262f919c3559ef640587ec` |
| `ql550cupswrapper` | `1.0.1` | `27fe7099e97eddab6b88f849a22477b7e6713cfbb68141acfe0b0623c1cabce2` |
| `ql570lpr` | `1.0.1` | `9250981dfda78e5cad89fc9f2b25793a050d418dfc50c906983a8a390bc608d3` |
| `ql570cupswrapper` | `1.0.1` | `5b7eecb46abda11a8d7bcca911f3f53127f4f316472c6a9e80ce37759d54e97f` |
| `ql580nlpr` | `1.0.1` | `fb226cae452d14f7dd16777e7094cd6371edc766bbaae47bd11e610678fbbdee` |
| `ql580ncupswrapper` | `1.0.1` | `ffd0b3acdd9ade4688d41b9c5401167ed230cbd3270d741bf29854a5947b0276` |
| `ql650tdlpr` | `1.0.1` | `55f9ef238e111cce8c6c321831e8bca92583a625e487dca416b19ca1a7e2766e` |
| `ql650tdcupswrapper` | `1.0.1` | `542d3c2c6cbc7951d9b9a792b42d570dd3baadc7c7a3d407f405bc25d9f790a9` |
| `ql1050lpr` | `1.0.6-0` | `75e92cf6f124c55590e610e29a4a4a274de89d3da563fc67028ca15b64c94dbb` |
| `ql1050cupswrapper` | `1.0.6-0` | `8b740bcc6d478482bab358faac3a5782d1fc31444270ec00ba4537fda35d9573` |
| `ql1060nlpr` | `1.0.6-0` | `8f95e14fb0601e5ec079c25ced79b667444573bb7721facd1831a1a7b73bc62c` |
| `ql1060ncupswrapper` | `1.0.6-0` | `6a42b70e5944d12e16920e7345d9969fdc27509ca59e72fba79169b7c4307c71` |
| `ql700pdrv` | `3.1.5` | `ff8006fc391bf451ce0ac7d1c85f10cbc2c8986d5aac2e24b194f20bf1a3a7c9` |
| `ql800pdrv` | `3.1.5` | `bc45e65f4a4af19d18af82dae23c7ffab3dca5f1ee3ab176e13b98bf507dd950` |
| `ql810wpdrv` | `3.1.5` | `84b3694efcffbbfbe891b17a92004aa4d092925b3228d11f23c29649b1c4fe02` |
| `ql820nwbpdrv` | `3.1.5` | `6aa6923c9c304bb222af12da25ee4126512c2593c2857324b43734d820281ad0` |
| `ql1100pdrv` | `2.1.4` | `4de864edec5c3d5bbcbc47c77d3fc90bae3b19b72a409d04f178e89437cfe2f3` |
| `ql1110nwbpdrv` | `2.1.4` | `93670aa9b11a8a4090777ca61648d32d6bd6c087d2a1998a4b5ac93b0b6b4a0a` |

### Resolved by approved decision 5 (2026-12-05)

The uncertainty about Brother's contractual conditions is kept on record. The maintainer accepts
it as residual risk, not as a blocker.

| ID | Uncertainty (as raised in issue #4) | Resolution |
|---|---|---|
| PV-01 | Whether the *Condition of Use* (use and reproduction only as needed for one's own use of one's own printer; no modification, adaptation or redistribution) allows an independently distributed SDK built from these documents | Implementation of functional interfaces is approved (decision 5). The contractual question stays **open in law and accepted as project risk**. Brother has not licensed Prent |
| PV-02 | Whether recording factual values in MIT-licensed docs, code or fixtures counts as reproducing or adapting the documentation; `docs/` ships in the sdist | Functional values in independently structured tables are approved. `docs/` stays in the sdist. Manual text, figures and examples are still not reproduced |
| PV-03 | `BRO-QL-V6`'s stricter notice against reproduction without prior approval (the only reference for the QL-700) | Covered by decision 5 in the same way: functional values may be implemented; the document itself is not reproduced; residual risk accepted |
| PV-04 | The references disclaim warranty and contain errors; Prent must not imply endorsement | Kept as a standing rule: evidence tags; "according to Brother's reference *X*"; conflicts (findings.md BR-C01 to BR-C20) are never resolved by guessing |

The earlier question about the complete Tusj identifier set (tusj-compatibility.md Q-01) was
resolved on 2026-12-04 by approved decision 4.
