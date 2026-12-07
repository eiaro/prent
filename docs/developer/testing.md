# Testing

Run `uv run --locked pytest` from the repository root. Unit tests cover the
SDK, image preparation, driver logic, and transport contracts. Protocol tests
check exact bytes and fixture observations. Integration tests exercise mock
transports, loopback TCP, and Linux named pipes where supported. Physical
printer tests are deselected by default and excluded from CI.

## Optional hardware smoke test

The smoke procedure requires an explicitly selected bidirectional USB printer.
Set `PRENT_HW_MODEL`, `PRENT_HW_CONNECTION`, and `PRENT_HW_MEDIA` for the attached
printer and loaded continuous roll. For example, a QL-700 in printer mode can
use `QL-700`, `usb://0x04f9:0x2042`, and `62` respectively. Use the actual
connection and roll. The selected printer must be idle and free of errors.

```sh
uv run --locked pytest -m "hardware and smoke" -s tests/hardware
```

Invoking the command authorizes one four-label interval-cut job. The smoke test
checks transmission and printer status before, during, and after the job. The
current harness expects `printed` on a QL-700 with qualified completion, or
`sent` on a model without qualified completion, plus complete packet evidence
in either case. See the [recorded QL-700 smoke run](../reference/hardware-verification.md#ql-700-usb-completion)
for the earlier bundle that expected `sent`. The test does not
inspect the resulting labels. An unavailable status channel prevents a passing
smoke test.

See the [bundle runbook](../../tests/hardware/bundle/README.md) for remote
execution, targeted diagnostics, and result files. Record model, firmware
when known, transport, media, options, revision, date, observed behavior, and
limitations in the [hardware evidence record](../reference/hardware-verification.md).
