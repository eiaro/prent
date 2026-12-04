# Protocol references

Every protocol behaviour implemented in Prent must trace to an entry here. Record the exact
document, its revision, where it was obtained and which models it covers. Do not record a
document as reviewed until someone has actually read it for the relevant behaviour.

## Status

No protocol documentation has been reviewed yet. No protocol behaviour is implemented.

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

Brother publishes *Software Developer's Manual – Raster Command Reference* documents for QL
models. Which revisions exist, and which models each covers, has **not yet been confirmed**;
the rows below are placeholders to fill in during M1.

| ID | Title | Revision | Obtained from | Models covered | Reviewed for |
|---|---|---|---|---|---|
| — | *to be recorded* | — | — | — | — |

Candidate models to locate documentation for (AGENTS.md §13; not a support claim):
QL-500/550/560/570, QL-580N, QL-600/650TD, QL-700, QL-710W/720NW, QL-800, QL-810W, QL-820NWB,
QL-1050/1060N, QL-1100/1110NWB, QL-1100NWB, QL-1115NWB.

Questions to answer from documentation rather than assumption:

- Print-head width in dots and resolution, per model.
- Raster line length and alignment, per model.
- Minimum and maximum print length.
- Compression modes supported, per model.
- Two-colour raster encoding (models and media that support it).
- Status packet layout and error bits.
- QL-800-series USB behaviour, including Editor Lite mode and status-response differences.
- USB vendor/product identifiers.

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
