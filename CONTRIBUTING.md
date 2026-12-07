# Contributing to Prent

Use Python 3.11 or newer and uv. Work on a focused branch and follow the
[engineering and contribution guidelines](AGENTS.md).

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
uv build
```

Run `uv lock` after a dependency change. Keep public behavior and limitations
documented alongside changes. See [testing](docs/developer/testing.md) for
test layers and hardware opt-in.

Before contributing protocol code or fixtures, read the
[source provenance policy](docs/provenance.md) and check the
[manufacturer references](docs/reference/protocol-references.md). Derive
protocol behavior from official documentation and approved factual evidence.
Do not copy, translate, or use GPL implementations as templates.
