# Testing

Run the workspace checks with Rust 1.95 or later:

```sh
cargo fmt --all -- --check
cargo check --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo test --locked --workspace
```

Build and verify the installed Python package with CPython 3.11 or later:

```sh
uv sync --locked
uv run --locked pytest
uv build
python .github/scripts/check_distribution.py dist
```

CI builds and installs five platform wheels plus the source distribution.
The public suite uses mock I/O, loopback TCP and SNMP, and synthetic images.
It needs neither private captures nor physical printers.

To run the optional private OEM corpus, use `python tests/oem_conformance.py`
with Pillow and the local capture directory. See the
[Rust guide](../../crates/prent/README.md#local-oem-conformance) for filters and
result definitions. Historical testing procedures are available in the
[v0.1.0 tag](https://github.com/eiaro/prent/tree/v0.1.0).
