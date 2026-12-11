# Driver development

Implement the Rust `Driver` trait and register it explicitly with
`DriverRegistry`. Resolve supported models and media from documented data.
Keep preparation deterministic and offline. Validate explicitly selected
options and return the effective options, payload and exclusive page offsets.

Use `preflight` for optional status checks before the job starts.
`submit` should return typed protocol failures and report `Printed` only
when the protocol supplies completion evidence. Return transport errors
to the core, which preserves ambiguity after a write attempt. Never
reconnect and replay a job automatically.

See the [core guide](../../crates/prent/README.md) and
[testing](testing.md) for mock I/O and private OEM comparison.
