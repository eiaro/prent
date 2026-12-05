# Prent

Prent is an extensible, vendor-independent Python SDK for thermal label printers.

It aims to provide one consistent programmatic interface for encoding, transmitting and
monitoring print jobs across printer manufacturers, models, command languages and transports.
Brother QL is the first planned driver family; Zebra and Intermec/Honeywell are planned later.

Prent is MIT-licensed and independently maintained.

> [!WARNING]
> **Pre-release.** Prent `0.1.0.dev0` contains the protocol-independent core (the domain
> model, the driver contract, the driver registry, the `Printer` facade, the transport contract
> and a mock transport), a raw TCP transport, a Linux device-file transport, a USB
> transport, a Brother QL model and media catalogue, image preparation and an uncompressed
> Brother QL raster encoder whose orientation is not yet established. It ships no printer
> drivers and cannot print anything on its own yet. Do not
> depend on it in production. See [ROADMAP.md](ROADMAP.md) for the planned milestones.

## Status

| Area | Status |
|---|---|
| Project scaffolding, packaging, CI | Implemented |
| Core SDK domain model (configuration, capabilities, media, geometry, options, outcomes, errors) | Implemented, tested in simulation ([API](docs/api.md)) |
| `Printer` facade, driver contract and registry | Implemented, tested in simulation with fake drivers ([API](docs/api.md), [driver development](docs/driver-development.md)) |
| Transport contract, connection parsing, mock transport | Implemented, tested in simulation ([transport development](docs/transport-development.md)) |
| TCP transport | Implemented, tested with socket doubles and loopback servers, not with a printer ([TCP transport](docs/transport-development.md#tcp-transport)) |
| Linux device-file transport | Implemented, tested with operating-system doubles and a local named pipe, not with a printer ([device-file transport](docs/transport-development.md#device-file-transport)) |
| USB transport (optional, `prent[usb]`) | Implemented, tested with a fake PyUSB, not with a USB device or printer ([USB transport](docs/transport-development.md#usb-transport)) |
| Brother QL model and media catalogue (QL-700, QL-820NWB; media `12`, `29`, `38`, `50`, `54`, `62`, `62x29`) | Implemented as data, unit-tested against the documented values, not verified on hardware ([API](docs/api.md#brother-ql-raster-catalogue)) |
| Monochrome image preparation (optional, `prent[image]`) and Brother QL geometry validation and padding | Implemented, unit-tested with synthetic images, not verified on hardware ([API](docs/api.md#image-preparation)) |
| Brother QL uncompressed raster encoding (single page, continuous media) and BR-HW01 orientation diagnostics | Implemented, byte-tested under explicit orientation hypotheses; orientation **not** established, not verified on hardware ([API](docs/api.md#brother-ql-raster-encoding)) |
| Brother QL raster driver (production orientation, compression, status, printing) | Planned |
| Physical hardware verification | Not started |
| Zebra, Intermec/Honeywell drivers | Future |

Status terms follow [AGENTS.md §21](AGENTS.md): *implemented*, *tested in simulation*,
*tested on physical hardware*, *experimental* and *planned* are kept distinct.

## Requirements

- Python 3.11 or newer.
- No mandatory runtime dependencies yet.
- Optional: Pillow 10.4.0 or newer for image preparation (`prent[image]`).
- Optional: PyUSB for the USB transport (`prent[usb]`), plus a native USB backend such as
  libusb 1.0 installed by the operator.

## Installation

Prent is not yet published to PyPI. Once released it will install with ordinary pip and has
no uv requirement:

```shell
python -m pip install prent
python -m pip install "prent[image]"  # with image preparation (Pillow)
python -m pip install "prent[usb]"  # with the optional USB transport (PyUSB)
```

## Development

Development uses [uv](https://docs.astral.sh/uv/). Development tools are pinned in the
committed `uv.lock`, and CI installs with `--locked` so that it fails if the lockfile is stale.

```shell
uv sync --locked                    # create .venv with the locked dev tools
uv run ruff check .                 # lint
uv run ruff format --check .        # formatting
uv run mypy                         # strict static type checking
uv run pytest                       # tests (never touches physical printers)
uv build                            # sdist and wheel into dist/
```

After changing dependencies in `pyproject.toml`, run `uv lock` and commit the updated
`uv.lock`.

Contributor and agent guidelines live in [AGENTS.md](AGENTS.md). Before contributing protocol
code, read [docs/provenance.md](docs/provenance.md): implementations must derive from
manufacturer documentation, and code from GPL-licensed printer libraries must not be copied,
translated or used as a template.

## Documentation

- [Architecture](docs/architecture.md)
- [Public API: core SDK](docs/api.md)
- [Driver development](docs/driver-development.md)
- [Transport development](docs/transport-development.md)
- [Protocol references](docs/protocol-references.md)
- [Source provenance](docs/provenance.md)
- [Hardware verification](docs/hardware-verification.md)
- [Roadmap](ROADMAP.md)
- [Changelog](CHANGELOG.md)

## Relationship to Tusj

[Tusj](https://github.com/eiaro/tusj) is Prent's first consumer; Prent is intended to replace
Tusj's GPL-licensed `brother-ql-next` dependency
([eiaro/tusj#14](https://github.com/eiaro/tusj/issues/14)). Prent does not depend on Tusj.

## License

[MIT](LICENSE) © 2026 Ronny Eia.

Brother, Zebra, Intermec and Honeywell are trademarks of their respective owners. Prent is not
affiliated with or endorsed by any printer manufacturer.
