# Supported printers and media

Prent supports monochrome Brother QL raster printing at 300 × 300 dpi. The
driver accepts the combinations below. Model and media IDs are case-sensitive.

## Media for every supported model

- Continuous: `12`, `29`, `38`, `50`, `54`, `62`
- Die-cut: `17x54`, `17x87`, `23x23`, `29x90`, `39x48`, `52x29`, `62x29`, `62x100`
- Round: `d12`, `d24`, `d58`

## Models and additional media

| Models | Additional media IDs |
|---|---|
| `QL-550`, `QL-570`, `QL-580N`, `QL-650TD`, `QL-700` | None |
| `QL-800`, `QL-810W`, `QL-820NWB` | `29x42`, `54x29`, `60x86` |
| `QL-1050`, `QL-1060N` | `102`, `102x51`, `102x152` |
| `QL-1100`, `QL-1110NWB` | `102`, `103`, `29x42`, `60x86`, `102x51`, `102x152`, `103x164` |

Use the connection type the printer exposes and the options it supports.
See [model capabilities](../reference/brother-ql/model-capabilities.md) for
cutting and compression limits. Two-colour and higher-resolution raster
encoding are outside this release.

## Status and completion

| Connection | Printer status and job errors | Successful transmission |
|---|---|---|
| TCP | Unavailable in the Brother driver | `sent` |
| Bidirectional USB, QL-700 | Status queries and printer-reported job errors | `printed` when the printer reports completion for every page, then returns to receiving without an error. Incomplete or inconsistent completion evidence yields `sent` when the status channel stays healthy. |
| Bidirectional USB, other models | Status queries and printer-reported job errors where supported | `sent` when no failure is reported and the status channel stays healthy |
| Write-only USB or Linux printer device | Unavailable | `sent` |

## Physical verification

Selected QL-700 USB cases include continuous and die-cut labels, copies,
multiple pages, and status observations. The QL-820NWB TCP records cover
orientation diagnostics on 62 mm continuous media. Other combinations may
have automated coverage. See [hardware verification](../reference/hardware-verification.md)
for the exact test conditions and limitations.
