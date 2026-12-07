# Driver development

Status: **driver contract version 1, implemented and tested in simulation with fake drivers**
(issue [#9](https://github.com/eiaro/prent/issues/9)). The transport contract that drivers use
is from issue [#11](https://github.com/eiaro/prent/issues/11) and leaves contract version 1
unchanged. Prent ships one driver, `brother_ql_raster` (issue
[#41](https://github.com/eiaro/prent/issues/41), `prent.drivers.brother_ql_raster.driver`),
which follows the patterns below and is a working example. The concrete transports are TCP
(`tcp_transport_factory`, issue [#13](https://github.com/eiaro/prent/issues/13)) and the Linux
device file (`device_file_transport_factory`, issue
[#15](https://github.com/eiaro/prent/issues/15)). The contract is
pre-1.0 and may change; every change increments `DRIVER_CONTRACT_VERSION` and is recorded in
[CHANGELOG.md](../CHANGELOG.md).

This guide is for authors of printer drivers, inside Prent or in separate packages. The public
types are described in [api.md](api.md). The reasons behind the rules are in
[architecture.md](architecture.md) (decisions 20 to 32).

## What a driver is

A driver implements **one printer command language**, or one family of compatible languages,
for the models it lists. Its identifier names that implementation, not a manufacturer:

- one manufacturer may need several drivers (for example a raster driver and a template driver);
- one model may appear in several drivers, one per command language it accepts;
- one driver may serve models from several manufacturers that implement the same language.

The identifier is lowercase ASCII, `[a-z][a-z0-9_]*`, stable across releases and compared
exactly. Name the protocol the driver speaks, not the vendor (decision 31). The Brother QL
raster driver will be `brother_ql_raster`. Names such as `zpl`, `epl`, `ipl`, `fingerprint`,
`tspl`, `brother_escp` and `brother_ptemplate` illustrate the rule for future drivers; none of
them is registered or implemented. Application-specific names (for example Tusj's
`brother_ql` configuration value) are mapped by the application, not by Prent.

## Before you write code

Read [provenance.md](provenance.md). Protocol code must come from manufacturer documentation or
other independently obtained factual specifications. Do not copy, translate or use as a
template code from GPL printer libraries. Record your references in
[protocol-references.md](protocol-references.md), and describe models only from established
specifications: an unknown capability is `Support.UNKNOWN`, never `SUPPORTED`.

## The contract

A driver is any object with these members. It need not inherit from a Prent class:
`prent.Driver` is a structural `typing.Protocol`, so mypy checks your driver against it.

```python
from collections.abc import Sequence

from prent import (
    DRIVER_CONTRACT_VERSION,
    Media,
    ModelProfile,
    PreparedJob,
    PrinterStatus,
    PrintOptions,
    PrintResult,
    PrintTarget,
)


class ExampleDriver:
    identifier = "example_raster"
    contract_version = DRIVER_CONTRACT_VERSION

    def models(self) -> Sequence[ModelProfile]: ...
    def media(self) -> Sequence[Media]: ...
    def resolve(self, model: str, media: str) -> PrintTarget: ...
    def prepare(self, target: PrintTarget, image: object, options: PrintOptions) -> PreparedJob: ...
    def submit(self, job: PreparedJob, connection: str) -> PrintResult: ...
    def test_connection(self, target: PrintTarget, connection: str) -> None: ...
    def query_status(self, target: PrintTarget, connection: str) -> PrinterStatus: ...
```

| Member | Hardware | Responsibility |
|---|---|---|
| `identifier` | no | Stable driver identifier |
| `contract_version` | no | The contract version the driver implements. Must equal `DRIVER_CONTRACT_VERSION` |
| `models()` | no | Supported model profiles, in a stable, documented order, unique identifiers (TC-ID-06) |
| `media()` | no | Every media the driver knows, in a stable, documented order, unique identifiers |
| `resolve(model, media)` | no | Validate the combination; return a `PrintTarget` with its printable area |
| `prepare(target, image, options)` | no | Validate options and image, prepare and encode; return a `PreparedJob` |
| `submit(job, connection)` | yes | Transmit once; return a `PrintResult` |
| `test_connection(target, connection)` | yes | Check reachability without printing |
| `query_status(target, connection)` | yes | Read status without printing; return a `PrinterStatus` |

Only the last three may communicate with a printer, and only through the connection string they
are given. Every other member must work with no hardware, no privileges and no optional
dependencies installed.

### Thread safety and state

Prent may call one driver object from several threads at once, for different printers
(TC-CN-10). Keep no per-job or per-connection state on the driver. Open each connection inside
`submit`, `test_connection` or `query_status`, and close it before returning.

### Errors

Raise `PrentError` subclasses for known failures, and chain the underlying exception
(`raise ... from exc`).

- `resolve` raises `UnknownModelError` for an identifier it does not know at all,
  `UnsupportedModelError` for a known model it does not support, `UnknownMediaError` for an
  unknown media, and `IncompatibleMediaError` (through `require_media_compatible`) for a known
  media that the model cannot use or that has not been verified on it (TC-ID-05, TC-ID-08).
- `prepare` raises `InvalidPrintOptionsError`, `UnsupportedCapabilityError` (through
  `require_supported` and `resolve_compression`) and `ImageValidationError`. Reject what the
  model cannot do; never ignore an option silently (TC-PJ-03).
- Errors without a `submission` argument (configuration, capability, option, image and
  prepared-job errors) mean *nothing was sent*. Raise them only before any job data is
  transmitted.

## Resolving targets

`resolve` returns `PrintTarget(driver, model, media, printable_area)`:

- `driver` is your identifier;
- `model` is the `ModelProfile` whose identifier equals the requested one;
- `media` is the `Media` whose identifier equals the requested one;
- `printable_area` is the raster area in dots for this model **and** media, from documented dot
  values (TC-MD-05). It has a length for fixed-length media and none for continuous media, and
  its width cannot exceed the model's `max_print_width_dots`.

Prent rejects a target for a different model or media with `DriverContractError`.

## Preparing jobs

`prepare` does everything that can be done without the printer: it validates the options
against the model's capabilities, validates the image, applies the documented transformations
(padding, alignment, thresholding) and encodes the job. It returns:

```python
PreparedJob(
    target=target,  # exactly the target passed in
    options=options,  # exactly the options passed in
    geometry=JobGeometry(width_dots, length_dots),  # effective raster size of one label
    image=prepared_image,  # a new preview object, never `image` itself (TC-IM-08)
    payload=encoded,  # the complete encoded job, exactly `bytes`
)
```

Rules:

- **Deterministic.** Identical inputs give identical output (TC-IM-06).
- **Complete and authoritative.** Put the whole encoded job in `payload`, as exactly `bytes`
  (not `bytearray`, `memoryview` or a subclass; `PreparedJob` rejects them). `submit` transmits
  `payload` and must never read `job.image`, prepare or encode again (TC-IM-10).
- **Independent of the input.** Encode from the input image during `prepare`, so that a caller
  changing that image afterwards cannot change the job. Return a **new** preview object, never
  the caller's `image`: the facade rejects that with `DriverContractError`, because a later
  change to the input would make the preview differ from the payload.
- **Effective geometry.** `geometry` is what will actually be printed: after padding, at the
  model's resolution. `PreparedJob` rejects a width larger than the printable width, a length
  longer than a fixed-length label, and a continuous length outside the model's minimum and
  maximum (TC-MD-04).
- **Feed and margins are yours.** There is no universal feed or margin field (decision 21).
  Resolve feed, margins and offsets from your model and media data. If your language has a
  configurable margin, validate the requested value in `prepare` and encode it in `payload`.
  TC-MD-02 (exposing the feed to applications) is still open.
- **Shallow versus deep immutability.** The job object is shallowly immutable, `payload` is
  deeply immutable, and `image` may be mutable (for example a Pillow image). Prent does not copy
  it; changing it in place changes only the preview.
- Prent rejects a job whose target or options differ from the ones passed in with
  `DriverContractError`.

The type of `image` is defined by the driver. Prent's own image preparation uses Pillow images.

### Reusing Prent's monochrome conversion

A driver that prints thresholded monochrome raster data can reuse `prent.imaging`
(`pip install "prent[image]"`, decision 48) instead of writing its own conversion:

- `check_image(image)` validates a Pillow input (supported modes, one frame, not empty);
- `to_monochrome(image, threshold)` composites transparency over white, takes Pillow's `"L"`
  luminance and applies the exact `Threshold` rule, returning a new mode `"1"` image;
- `pad_centred(image, length)` centres a mode `"1"` image in white rows (`centred_padding`
  gives the split; an odd extra row goes at the bottom).

Keep your geometry rules (printable width, length limits, where padding goes) in your driver,
and check the image's size before converting it. Import Pillow lazily, as `prent.imaging` does,
so that importing your driver works without it. The Brother QL preparation
(`prent.drivers.brother_ql_raster.prepare_image`, decision 49) is an example: it validates the
documented geometry, converts, pads and returns a `PreparedImage` that owns its pixels. It does
not align the content on the print head; that is part of encoding.

## Submitting jobs

`submit` receives a job that Prent has already checked: it is a `PreparedJob` whose target
equals the printer's (same driver identifier, model profile and capabilities including
resolution, media and printable area). Check that `payload` has the form your driver produces.

Transmit the job **once**. Never reconnect and resend after transmission may have begun
(TC-CN-09). Report what you can honestly establish:

| Situation | Do this |
|---|---|
| Could not connect; nothing sent | Raise `TransportConnectionError(..., submission=NOT_STARTED)` |
| Other known failure before the first byte | Raise the matching `PrentError` (`NOT_STARTED`) |
| Failure during the first write | `INTERRUPTED`, unless the transport establishes that no job data was transmitted (then raise it: `NOT_STARTED`) |
| Failure after part of the job was written | Return `PrintResult(UNKNOWN, INTERRUPTED, error)` |
| Printer reported an error during or after the job | Return `PrintResult(FAILED, submission, PrinterError(..., conditions=...))`; partial output is possible |
| Everything written; no completion evidence | Return `PrintResult(SENT, COMPLETED)` |
| Everything written; printer confirmed completion | Return `PrintResult(PRINTED, COMPLETED)`; only on sufficient documented evidence, and only for a model whose `status_reporting` is `SUPPORTED` |
| Everything written; then a status read failed or was unclear | Return `PrintResult(UNKNOWN, COMPLETED, error)` |

`PrintResult` itself rejects impossible combinations with `InvalidPrintResultError`.

Prent also normalises what you raise, as a safety net:

- `TransportError`, `ProtocolError` or `PrinterError` whose `submission` is `INTERRUPTED` or
  `COMPLETED` is converted to a result: `FAILED` for `PrinterError`, `UNKNOWN` for the others.
  Returning the result yourself is preferred, because you know more.
- A returned `FAILED` result with `NOT_STARTED` is raised as its error.
- `InvalidPrintResultError` raised inside `submit` becomes `DriverContractError` with
  `submission=INTERRUPTED`, chained: the job may have been sent, so its `NOT_STARTED` state is
  not trusted.
- A return value that is not a `PrintResult` becomes `DriverContractError` (`INTERRUPTED`).
- `PRINTED` for a model whose `status_reporting` is not `SUPPORTED` becomes
  `DriverContractError`.
- Any other exception (`TypeError`, `KeyError`, ...) propagates unchanged. Prent never turns a
  programming error into an operational result. Such an exception does **not** establish that
  nothing was printed, because `submit` had already been called. Applications are told to treat
  it as an unknown outcome; avoid it by catching your expected operational failures and
  reporting them as described above.

Copies are part of the job and are transmitted as one submission (TC-PJ-01). Per-copy outcome
reporting is not part of contract version 1.

## Using transports in submit

Drivers talk to printers only through the transport contract
([transport-development.md](transport-development.md)). Take a `TransportFactory` and
`TransportTimeouts` as constructor arguments, so that tests can inject
`MockTransportFactory` (dependency injection). Keep no transport on the driver object: create
one per hardware operation (decision 26) and use it once.

```python
from prent import PreparedJob, PrintOutcome, PrintResult, SubmissionState, TransportError
from prent.transports import (
    Transmission,
    TransportFactory,
    TransportTimeouts,
    parse_connection,
)  # default_transport_factory selects TCP, USB or the device file from the scheme


class ExampleDriver:
    def __init__(
        self,
        transport_factory: TransportFactory,  # in a real driver, default to Prent's factory
        timeouts: TransportTimeouts | None = None,
    ) -> None:
        self._factory = transport_factory
        self._timeouts = timeouts or TransportTimeouts()

    def submit(self, job: PreparedJob, connection: str) -> PrintResult:
        address = parse_connection(connection)  # ConfigurationError: nothing was sent
        transport = self._factory(address, self._timeouts)  # no I/O yet
        transmission = Transmission(transport, job.payload)
        try:
            with transport:  # open: TransportConnectionError, NOT_STARTED
                transmission.send()  # the whole payload, continuing partial writes
        except TransportError as exc:
            error = transmission.classify(exc)  # the job's state, not the connection's
            if error.submission.may_have_reached_printer:
                return PrintResult(PrintOutcome.UNKNOWN, error.submission, error)
            if error is exc:
                raise
            raise error from exc
        return PrintResult(PrintOutcome.SENT, SubmissionState.COMPLETED)
```

Rules:

- **Parse in the driver.** `Printer` passes the connection string verbatim and does not parse
  it (decision 40). Accept only the schemes your driver can serve; reject others with
  `ConfigurationError` before creating a transport.
- **One `Transmission` per submission, for every write and read of the job.** It continues
  partial writes, never resumes after a failed write, and gives each error the job's
  submission state. A successful write does not complete a job that needs more writes; a failed
  read does not erase what was sent.
- **Classify every `TransportError`**, including those from `open` and `close`, with
  `transmission.classify`. Raise it when it is `NOT_STARTED`; otherwise return a result.
  Returning `UNKNOWN` with `COMPLETED` after a failed status read is correct: everything was
  sent, completion is unknown.
- **Read only when it is supported.** Check `transport.capabilities.reading` (or the model's
  `status_reporting`) *before* sending. A write-only transport gives `SENT` (D4-SENT).
  `transmission.read` on a transport that cannot be read raises `DriverContractError` once job
  data may have been sent.
- **Assemble messages from partial reads.** `read(n)` may return fewer than `n` bytes. Keep a
  monotonic deadline of your own if a reply may take longer than one `read` timeout.
- **Never reconnect, rewrite or resend.** Not after a timeout, not after a zero-transfer
  failure. Retrying is the application's decision.
- **Prefer writing control bytes through the job payload.** Bytes written on the same
  connection outside the `Transmission` make a later zero-transfer failure count as
  `INTERRUPTED` (a conservative, documented limitation).

## Connection tests and status

`test_connection` returns `None` when the printer is reachable and raises `TransportError`
(`NOT_STARTED`) when it is not. It must not print. With transports: parse the connection,
create a transport, open and close it (`with transport: pass`), and transmit no job data.

`query_status` returns `PrinterStatus(errors=(PrinterCondition(code, description), ...))`.
Condition codes are stable, machine-readable identifiers that you define and document. Prent
calls `query_status` only when the model's `status_reporting` is `SUPPORTED`. Raise
`UnsupportedCapabilityError` when status cannot be read over the given connection (for example
over a write-only transport; TC-ST-08). Use `require_readable(transport)`, which raises that
error for a transport whose `reading` is not `SUPPORTED`. Call it **after** `open()`: a transport
may report `reading` as `UNKNOWN` until it is open and refine it once when `open()` succeeds
(the USB transport does; decision 43). Before sending job data, check readability the same way
if the submission needs to read.

`PrinterStatus` also takes keyword-only `state` (`PrinterState`), `media` (`ReportedMedia`),
`notices` (conditions that are not errors) and `raw` (the undecoded message, for diagnostics);
fill what your protocol reports. Report every error the printer sets, including ones your
reference does not define, as a condition: never drop one silently.

### Effective status support (optional member)

A driver may also provide `status_capabilities(target, connection) -> StatusCapabilities`
(issue #43). It is **not** part of the `Driver` protocol, so contract version 1 is unchanged and
drivers without it stay valid; `Printer.status_capabilities()` then reports every value as
`UNKNOWN` (`UNSUPPORTED` if the model's `status_reporting` is). If you provide it:

- Decide without I/O, from the target and the connection string (its scheme), and raise
  `ConfigurationError` for an invalid connection string.
- Mark `query`, `job_errors` and `completion` `SUPPORTED` only where the model, your
  implementation **and** the transport establish them; the facade raises
  `DriverContractError` for support the model's `status_reporting` lacks. A capability of the
  printer hardware alone is not enough (for example a status packet that no documented channel
  carries over TCP).
- Keep `submit` and `query_status` consistent with it: report `PRINTED` only where
  `completion` is `SUPPORTED`, and reject `query_status` where `query` is not.
- Put a short, user-facing explanation in `description`, for example why results are `sent`.

Reading status after a job: read through the job's `Transmission`, so read errors carry the
job's submission state, and bound the whole wait with your own monotonic deadline: a read
timeout bounds one read only. Never attribute status that arrived before your job to it. The
Brother driver sends a status request before the job and discards everything queued before
the reply (architecture decision 58).

Reading status while a job is being sent: send the payload in parts with
`Transmission.send(size)` and, between them, call `Transmission.poll(max_bytes, timeout)`
with a short `timeout`; it returns `b""` when nothing arrived. Check `Transmission.can_poll`
first: only transports that implement `PollableTransport` can be polled, and a driver must
still work without it (decision 59). Never resend a part, and keep reading and writing on one
thread.

## Registering a driver

### As an installed plugin

Declare an entry point in the `prent.drivers` group of your package. The entry-point name is the
driver identifier. The object reference must be a zero-argument callable that returns the
driver, normally the class:

```toml
[project.entry-points."prent.drivers"]
example_raster = "prent_example:ExampleDriver"
```

Prent reads entry-point metadata when a registry is created, and imports your module only when
the identifier is first requested. Keep the import light and free of side effects: do not
connect to hardware, read devices or require optional dependencies at import or construction
time.

Prent checks the loaded driver:

| Problem | Error |
|---|---|
| Nothing provides the identifier | `DriverNotFoundError` (with `.available`) |
| Two entry points with different object references use the identifier | `DuplicateDriverError` (with `.sources`) |
| Importing the module or calling the factory fails | `DriverLoadError`, original exception as `__cause__` |
| Not a zero-argument callable; a member is missing; `contract_version` differs; the reported `identifier` differs from the entry-point name | `IncompatibleDriverError` (a `DriverLoadError`) |

Entry-point names that are not valid identifiers are ignored with a warning on the
`prent.core.registry` logger. Prent never installs, downloads or searches for drivers anywhere
else. Installed plugins are trusted local code.

### Explicitly

Tests and embedded applications can register a driver object directly:

```python
from prent import DriverRegistry, Printer

registry = DriverRegistry()  # empty: no entry points
registry.register(ExampleDriver())
printer = Printer(
    driver="example_raster",
    model="EX-1",
    media="50x30",
    connection="tcp://192.0.2.10:9100",
    registry=registry,
)
```

`register` applies the same contract checks and rejects an identifier that is already registered
or provided by an entry point. Registering in `prent.default_registry()` affects the whole
process; prefer a separate registry.

## Contract versions

`contract_version` must equal `prent.DRIVER_CONTRACT_VERSION`. Before Prent v1.0.0 only an exact
match is accepted, and any change to the driver members, their arguments or their semantics
increments the version. Version 1 is the contract described here. A compatibility and
deprecation policy for third-party drivers is planned for v1.0.0 (ROADMAP).

## Testing a driver

- Unit-test `models`, `media`, `resolve` and `prepare` without hardware. Assert exact error
  types for unknown, unsupported and incompatible identifiers.
- Test encoding byte for byte against fixtures with documented provenance (AGENTS.md §17).
- Test `submit` with `prent.transports.mock` for every row of the submission table above:
  connection refused (`open_failure`), a confirmed first-write failure (`MockFailure()`), an
  ambiguous first-write failure delivering none, some and all of the call
  (`MockFailure(ambiguous=True, delivered=...)`), a failure after a partial write, partial
  writes and reads, read timeouts after complete transmission, and close failures. Assert
  `written`, `received` and `calls`, and that the factory was called once (no reconnect).
  `tests/support/transport_drivers.py` and `tests/integration/test_transport_submission.py`
  show the pattern with a fictional protocol.
- Hardware tests are opt-in (`-m hardware`), need explicit printer selection and are recorded in
  [hardware-verification.md](hardware-verification.md).

Prent's own tests use the fake drivers in `tests/support/fake_drivers.py` as a pattern. They
are fictional and encode no real protocol.
