# Prent development CLI

From the repository root, install the checkout with `python -m pip install ".[image]"`.
The CLI stays in the checkout. Use `--help` after any command for its options.

```sh
python tools/prent_cli.py drivers
python tools/prent_cli.py models --driver brother_ql_raster
python tools/prent_cli.py media --model QL-700
python tools/prent_cli.py discover --timeout 3
python tools/prent_cli.py status --media 62
python tools/prent_cli.py prepare label.png --model QL-700 --media 62 --output job.bin
python tools/prent_cli.py test geometry --model "Rhino 6000" --media 9 --width 480 --height 50
python tools/prent_cli.py test feed --model QL-700 --media 62 --width 600 --height 900 --feed-axis y
```

Supply the catalog media ID explicitly. With a model, preparation and pattern
generation run offline. Otherwise the CLI looks for one supported USB printer.
Live commands also use USB discovery unless given both `--model` and
`--connection`. With multiple supported printers, copy the intended URI
from `discover`. Timeouts are in seconds and default to 5.

| Pattern | What to inspect |
| --- | --- |
| `geometry` | Border, diagonal and upper-left block for clipping and orientation |
| `head` | Eight-dot black bands alternating with eight blank steps for missing dots |
| `feed` | Ticks every 10 pixels with full-width marks every 100 pixels |
| `dense` | Solid black raster for transfer load |
| `long` | Full and half-span bands every 512 steps, long blank runs and a final line |

Choose dimensions in pixels. For long transfers, enlarge the feed dimension.
Use `--feed-axis x` (default) for Rhino and `--feed-axis y` for Brother QL.
The axis changes generated marks only. Supplied images retain their dimensions
and orientation. Use `--output` with prepare, test or print to save a new
payload file for inspection. It may contain private label data. Never send
the file directly to a device.

## Physical testing

```sh
python tools/prent_cli.py print label.png --model QL-700 --media 62 --connection usb://0x04f9:0x2042
python tools/prent_cli.py test head --media 62 --width 600 --height 200 --feed-axis y --print
```

Check the selected printer, installed stock and job size before typing
`PRINT` in an interactive terminal. Piped confirmation is rejected.
The CLI queries status and submits the prepared job once.
It reports preparation and submission times separately. `SENT` leaves
physical completion unconfirmed. Inspect the printer after an interruption,
`FAILED` or `UNKNOWN`. The CLI never retries.

## Rhino 6000 offset-36 check

This test-only path prints a 120 × 50 frame, diagonal and upper-left block
on absolute dots 36–85. It uses the same encoder and feed as production.
The generic CLI always uses production placement. Preview without USB
from the checkout root in PowerShell.

```powershell
$env:PRENT_RHINO_OFFSET36_PRINT = '0'
cargo test --locked -p prent --lib rhino_offset_36 -- --ignored --nocapture
```

For one label, connect a single original Rhino 6000 with working 9 mm
tape, close the cover and use an interactive terminal.

```powershell
$env:PRENT_RHINO_OFFSET36_PRINT = '1'
try {
    cargo test --locked -p prent --lib rhino_offset_36 -- --ignored --nocapture --test-threads=1
} finally {
    $env:PRENT_RHINO_OFFSET36_PRINT = '0'
}
```

Type `PRINT 9MM` to authorize once. Wait for feed to stop and cut manually.
Check all four edges, particularly the long lines at dots 36 and 85.
Record clearance at both tape edges and any missing segments. A successful
submission alone cannot establish that the whole frame printed.

## Original Rhino 6000 absolute comb (developer diagnostic)

Use a Rust checkout and run these PowerShell commands from the repository
root. This test-only diagnostic shares Prent's encoder, USB preflight,
status polls and single submission path. It bypasses the normal image
placement only for this fixed pattern. It does not change the 9 mm profile.

**Offline preview** prints the complete numbered diagram and a hex dump of
the 439-byte payload. No USB connection is opened.

```powershell
$env:PRENT_RHINO_COMB_PRINT = '0'
cargo test --locked -p prent --lib rhino_comb -- --ignored --nocapture --test-threads=1
```

**One physical label** requires exactly one accessible original Rhino 6000
(`0922:0016`), working 9 mm tape and a closed cover. The printer cannot
verify tape width. The comb may address dots outside the tape. Check the
cassette before typing `PRINT 9MM` at the terminal prompt. Enter anything
else to cancel before USB access.

```powershell
$env:PRENT_RHINO_COMB_PRINT = '1'
try {
    cargo test --locked -p prent --lib rhino_comb -- --ignored --nocapture --test-threads=1
} finally {
    $env:PRENT_RHINO_COMB_PRINT = '0'
}
```

Read the outcome in the output. A passing test alone does not mean a label
printed. Wait for feed to stop before cutting manually. Inspect the printer
after any interruption. No job is replayed.

### Reading the comb

The first end out goes on the left, printed side up. Feed runs right.
Each row below is one absolute head dot. The preview lists every row from
28 through 95. The even comb comes first, then the odd comb.

```text
dot  even                    odd
 28  ####........................
 29  ........................####
 30  ####........................
 31  ........................####
 32  ############..##............
 33  ........................####
 ...
 40  ########....................
 ...
 48  ############..##............
 ...
 56  ########....................
 ...
 63  ........................####
 64  ############..##..##........
 65  ........................####
 ...
 72  ########....................
 ...
 80  ############..##............
 ...
 88  ########....................
 ...
 94  ####........................
 95  ........................####
```

Find dot 64 by its two detached ticks. Count by two within each comb.
Every eighth dot has a longer tooth and every sixteenth has a detached
tick. The pattern uses 28 feed columns and 330 black pixels, plus the
usual 20 leading and 130 trailing blank columns.

Record the first and last visible indices in each comb, gaps inside the
window and distances from the outer marks to both tape edges. Prior tests
showed a clipped lower border at 44–93 and a complete image at 44–83.
Treat missing edge marks as possible clipping. An isolated internal gap
can indicate a head or media issue and does not establish a failed element.
