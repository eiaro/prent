# Transport development

Status: **transport contract, connection parsing, job transmission tracking and a mock
transport implemented, tested in simulation** (issue
[#11](https://github.com/eiaro/prent/issues/11)). The **TCP transport** is implemented and tested
with socket doubles and loopback servers (issue [#13](https://github.com/eiaro/prent/issues/13),
[below](#tcp-transport)). The **Linux device-file transport** is implemented and tested with
operating-system doubles and a local named pipe (issue
[#15](https://github.com/eiaro/prent/issues/15), [below](#device-file-transport)). The USB
transport is a separate M3 issue ([ROADMAP](../ROADMAP.md)), not implemented. The
contract is pre-1.0 and may change; changes are recorded in [CHANGELOG.md](../CHANGELOG.md).
The maintainer approved the contract (decisions 33 to 40) on 2026-12-05.

This guide is for authors of transports and for driver authors who use them. The public names
are in [api.md](api.md#transports). The reasons behind the rules are in
[architecture.md](architecture.md) (decisions 33 to 40).

## What a transport is

A transport moves **bytes** between Prent and one printer connection. It knows no manufacturer,
model, media or command language. Everything that gives the bytes meaning belongs to the
driver:

| Transport | Driver |
|---|---|
| Connection lifecycle, resource ownership, cleanup | Which transport to use, and when to open and close it |
| Writing bytes, reporting partial writes | Encoding the job; which bytes form the job |
| Reading bytes, reporting partial reads | Assembling and interpreting status packets |
| Enforcing per-operation timeouts | Deadlines across several operations (for example waiting for a status reply) |
| Reporting transport failures with the connection's state | Classifying the *job's* outcome; page boundaries; print-completion evidence |
| — | USB interface and endpoint selection, passed to the transport (USB issue) |

Transports live in `prent.transports`, which imports only the standard library and
`prent.core`. A test enforces this, and that the core never imports transports.

## Connection identifiers

`parse_connection(identifier)` turns a connection string into a typed address without any I/O:
no name resolution, USB enumeration, device access or network communication. Each address keeps
the original string verbatim as `identifier`; nothing is normalised. Malformed identifiers raise
`ConfigurationError` (`submission=NOT_STARTED`).

| Form | Address | Rules |
|---|---|---|
| `tcp://HOST` | `TcpAddress(host, port=9100)` | `HOST` is dotted-decimal IPv4 or an RFC 1123 host name (ASCII letters, digits, hyphens; labels 1–63; at most 253 characters). Names of only digits and dots must be valid IPv4 |
| `tcp://HOST:PORT` | `TcpAddress(host, port)` | `PORT` is 1–65535 in ASCII digits; leading zeros are accepted |
| `tcp://HOST:` | `TcpAddress(host, port=9100)` | An empty port means the default port, as in Tusj |
| `usb://0xVVVV:0xPPPP` | `UsbAddress(vendor_id, product_id, serial=None)` | Exactly four hex digits after each lowercase `0x`, either case |
| `usb://0xVVVV:0xPPPP/SERIAL` | `UsbAddress(..., serial)` | `SERIAL` is Python `[\w.-]+`, kept exactly |
| `file:///dev/usb/lpN` | `DeviceFileAddress(path)` | `N` is ASCII digits; no other path. `path` is a `PurePosixPath` |

Schemes are lowercase and exact. IPv6, user information, paths after the host, queries,
fragments and other schemes are rejected. IPv6 is out of scope for now; `host` is a plain
string, so a bracketed IPv6 form can be added later without changing `TcpAddress`. `DEFAULT_TCP_PORT` (9100) is a compatibility default
(D4-9100), not a manufacturer value. Addresses compare by identifier: `tcp://h` and
`tcp://h:9100` (and `tcp://h:`) name the same endpoint but are different identifiers.

These rules accept every connection string Tusj v0.4.0 accepts (TC-CN-04), including
`tcp://HOST:`, with three exceptions that Tusj accepts only through lenient checks
([MG-07](tusj-compatibility.md#14-maintainer-decisions-2026-12-04)). The maintainer approved
them on 2026-12-05 as intentional validation improvements (decision 38, D11-STRICT):

| Tusj accepts | Prent | Reason |
|---|---|---|
| Non-ASCII digits in the port (for example Arabic-Indic or full-width) | rejected | Malformed port; some such values crash Tusj's own check |
| Host name labels longer than 63 characters | rejected | Not an RFC 1123 host name (§3.4 says RFC 1123) |
| Non-ASCII digits in `file:///dev/usb/lpN` | rejected | No such device name exists |

**USB selection** (TC-CN-05), applied by the USB transport, not by parsing: with a serial, only
a device whose vendor ID, product ID and serial all match is used. Without a serial, the device
is used only when exactly one device matches the IDs; several matches are an error, never an
arbitrary choice.

## The contract

`Transport` and `ReadableTransport` are structural `typing.Protocol`s, checked by mypy and, for
member presence, by `isinstance`.

```python
class Transport(Protocol):
    @property
    def capabilities(self) -> TransportCapabilities: ...
    def open(self) -> None: ...
    def write(self, data: bytes | memoryview) -> int: ...
    def close(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type, exc, traceback) -> None: ...


class ReadableTransport(Transport, Protocol):
    def read(self, max_bytes: int) -> bytes: ...
```

### Lifecycle

- **Construction performs no I/O.** A `TransportFactory` builds the transport; it is not open.
- **Single use.** `open()` once, then I/O, then `close()`. Opening twice, or after `close()`,
  raises `RuntimeError`. A transport never reconnects; a new connection is a new transport,
  created by the driver (decision 26).
- **`open()`** establishes the connection within the `connect` timeout. On failure it raises
  `TransportConnectionError` or `TransportTimeoutError` with `NOT_STARTED`, holds no resources
  and counts as closed.
- **`close()`** is idempotent, releases every resource, never transmits buffered data (writes
  are not buffered in user space) and never blocks indefinitely. A failure is raised once, as a
  `TransportError`, after releasing what it can.
- **Context manager.** `__enter__` opens and returns the transport; `__exit__` closes it and
  never suppresses an exception. If an exception is already propagating and `close()` fails
  with a `TransportError`, the close error is added to the propagating exception as a note
  instead of replacing it, so the original error and its submission state survive.
- **Threads.** A transport is used by one thread. Different printers use different transports
  (TC-CN-10).

### Writing and partial writes

`write(data)` returns how many bytes from the start of `data` the transport accepted: from 1 to
`len(data)`, or it raises. Fewer than `len(data)` is a **partial write**; the caller continues
with `data[count:]`. That is not a retransmission: those bytes were not accepted. An empty
`data` raises `ValueError`.

*Accepted* means handed to the operating system or device driver. Prent counts accepted bytes as
**transmitted**. That is never evidence that the printer received, let alone printed, them
(D4-PRT, MG-05).

A transport never silently drops part of `data` and never reports bytes it did not accept.

### Reading

Only a transport whose `capabilities.reading` is `SUPPORTED` may be read. `read(max_bytes)`
waits at most the `read` timeout for the first byte, then returns 1 to `max_bytes` bytes
(possibly fewer: a **partial read**). It never returns `b""`: no data in time raises
`TransportTimeoutError`, and a connection closed by the printer raises
`TransportConnectionError`. Reading never transmits job data. A transport that receives
zero-length packets meaning "no data yet" (documented for Brother QL USB during cooling) keeps
waiting within the timeout instead of returning them.

Write-only transports need not implement `read` at all. A transport whose `reading` is not
`UNSUPPORTED` must implement it. `require_readable(transport)` returns the transport as a
`ReadableTransport` or raises `UnsupportedCapabilityError` (`NOT_STARTED`) when reading is
`UNSUPPORTED` or `UNKNOWN`.

### Capabilities

`TransportCapabilities(reading, timeouts)`, each a three-state `Support` defaulting to
`UNKNOWN`:

- `reading`: bidirectional communication is available (`SUPPORTED`), not available
  (`UNSUPPORTED`), or not established (`UNKNOWN`, for example where reading is undocumented).
- `timeouts`: the transport enforces its `TransportTimeouts` for every blocking operation. A
  transport that cannot bound an operation says so and documents which one.

Discovery, persistent connections and status availability per transport and model are not
modelled; they are added when a transport or driver needs them.

### Timeouts (TC-CN-08)

`TransportTimeouts(connect=5.0, write=10.0, read=5.0)`, in seconds. Each value must be a finite,
positive `int` or `float` (stored as `float`); zero, negatives, infinity, NaN and `bool` raise
`ConfigurationError`. There is **no "wait forever"**.

Each limit applies to **one call** of one operation:

| Limit | Bounds |
|---|---|
| `connect` | One `open()` call as a whole, including any name resolution the transport performs |
| `write` | How long one `write()` call may wait without accepting any byte. A call that makes progress returns a partial write, so this bounds a stall, not a whole job |
| `read` | How long one `read()` call may wait for its first byte |

There is no whole-job deadline in the transport contract. A job written in many calls may take
longer than `write` in total; that is intended, because a large job on a slow printer is not a
failure while it makes progress. A driver that needs a deadline across operations keeps its own
with `time.monotonic()` and treats its expiry like any other failure, classified by job state.

The defaults are **provisional, general-purpose** values that suit a blocking web request
(TC-CN-08; approved 2026-12-05). They are not printer-specific and not verified on hardware; a
printer that pauses (for example while cooling) may need longer values (BR-HW). Concrete
transports enforce them in their own issues.

Transport I/O timeouts are not printer processing deadlines. How long a printer may take to
finish a job or report completion is a driver concern, kept separate from these limits.

### Errors and submission state

Operational failures raise `TransportError`, `TransportConnectionError` or
`TransportTimeoutError`, with the underlying exception chained (`raise ... from exc`).

A transport cannot know which of its bytes form a job, so the `submission` of its errors
describes **the connection** (decision 35):

| `submission` | Meaning |
|---|---|
| `NOT_STARTED` | The transport establishes that no byte written on this connection, including by the failing call, can have been transferred |
| `INTERRUPTED` | Anything else: bytes were accepted earlier on this connection, or the failing call may have transferred some or all of its data |
| `COMPLETED` | Never used by transports |

A write failure is `INTERRUPTED` unless zero-byte transfer is **established**, for example
because the failure happened before any data was handed to the operating system. When in doubt,
report `INTERRUPTED`. This rule is conservative: an error that escapes a driver unclassified can
never make a job that may have printed look as if it did not.

Programming errors (writing before `open`, opening twice, reading a write-only transport, an
empty write, a bad `max_bytes`) raise `RuntimeError`, `TypeError` or `ValueError`, never a
`PrentError`: they say nothing about what reached the printer.

### Factories and dependency injection

```python
class TransportFactory(Protocol):
    def __call__(self, address: ConnectionAddress, timeouts: TransportTimeouts) -> Transport: ...
```

A factory selects and constructs a transport for a parsed address, with no I/O. If it cannot
serve the address (unsupported scheme, missing optional dependency) it raises a `PrentError`
with `NOT_STARTED`. Drivers receive their factory and timeouts at construction, so tests inject
`MockTransportFactory` (decision 37). `tcp_transport_factory` serves `tcp://` addresses and
`device_file_transport_factory` serves `file://` addresses. Prent has no default factory covering
every scheme yet: the USB transport does not exist.

## Job transmission and submission certainty

A transport's state is about one connection; a job's state is about one payload. A successful
write does not complete a job that needs several writes, and a failed read must not erase what
was sent. `Transmission(transport, payload)` keeps the job's state for the driver
(decision 36):

| Member | Purpose |
|---|---|
| `send(size=None)` | Write the next `size` payload bytes (all remaining by default), continuing partial writes until they are accepted |
| `read(max_bytes)` | Read from the printer; failures carry the job's state |
| `classify(error)` | Give any transport error raised during the submission (from `open`, `close`, ...) the job's state |
| `state` | `NOT_STARTED`, `INTERRUPTED` or `COMPLETED` for the job |
| `bytes_sent`, `remaining_bytes`, `total_bytes`, `failed` | Progress |

Job state:

| `state` | When |
|---|---|
| `NOT_STARTED` | No payload byte accepted, and no payload write failed ambiguously: **failure before any job data could have been transmitted** |
| `INTERRUPTED` | Some payload bytes accepted, or a payload write failed without establishing zero transfer, and not all bytes confirmed: **none, some or all of the job may have been transmitted** |
| `COMPLETED` | Every payload byte accepted: **transmission completed**. Not evidence of printing |

Errors raised by `send` and `read` already carry the job's state. When it differs from the
transport's, a new error of the same kind is raised with the transport's error as `__cause__`
and the byte counts in its message. For example, a status read that times out after the whole
job was sent is a `TransportTimeoutError` with `COMPLETED`, even though the transport reported
`INTERRUPTED` for its connection.

Rules that keep a submission from being repeated (TC-CN-09, MG-06):

- After any failed write, `send` raises `RuntimeError` and writes nothing: **a transmission is
  never resumed after a failure**, even one that established zero transfer.
- Continuing a partial write is not retransmission: only bytes the transport did not accept are
  offered again.
- The transport is single-use, so it cannot be reopened, and nothing in Prent reconnects.
- A transport that returns an impossible count from `write` (0 for non-empty data, negative,
  more than offered, or not an `int`, `bool` included) raises `TransportContractError`, a
  `TransportError` subclass that distinguishes a transport defect from expected operational
  failures. The job is at least `INTERRUPTED`; the bad count is never added, so it cannot loop
  or report completion, and nothing is written again. A `read` that returns anything other than
  1 to `max_bytes` bytes raises it too, with the job's state unchanged. An unexpected exception
  from `write` (for example `OSError` or `KeyboardInterrupt`) propagates unchanged and leaves
  the job `INTERRUPTED`.
- Cleanup cannot erase or downgrade certainty: `classify` never lowers a job state the
  `Transmission` already established, and a close failure while another error propagates is a
  note on that error, not a replacement.
- Reading a transport that cannot be read raises `UnsupportedCapabilityError` before any job
  data is sent, and `DriverContractError` with the job's state afterwards, so that the defect
  cannot look like a failure before submission.

Known limitation: bytes that a driver writes on the same connection *outside* the
`Transmission` (for example a status request before the job) make the transport report
`INTERRUPTED` for later failures. If the job's first write then fails with zero transfer
established, the job is still reported `INTERRUPTED`: conservative, but less precise than it
could be. See decision 35.

How a driver uses this is in
[driver-development.md](driver-development.md#using-transports-in-submit).

## Mock transport

`prent.transports.mock` provides a deterministic, in-memory transport for driver tests
(TC-PK-06). It never sleeps, touches no network or device and interprets no printer command.

```python
from prent import TransportTimeoutError
from prent.transports.mock import MockFailure, MockTransport, MockTransportFactory

transport = MockTransport(
    writes=[512, MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=100)],
    reads=[b"\x80\x20", b"rest of a reply"],
)
factory = MockTransportFactory(transport)  # inject into the driver under test
```

| Feature | How |
|---|---|
| Record transmitted bytes | `written` (accepted), `received` (accepted plus ambiguous deliveries), `offered` (each `write` call's data) |
| Partial writes | An `int` write step accepts at most that many bytes |
| Scripted and partial reads | `bytes` read steps, returned at most `max_bytes` at a time; an exhausted script times out |
| Connection failures | `open_failure=MockFailure(error=TransportConnectionError, cause=OSError(...))` |
| Read and write timeouts | `MockFailure(error=TransportTimeoutError)` as a read or write step |
| Confirmed pre-transmission failure | `MockFailure(...)` as a write step (`ambiguous=False`, the default) |
| Ambiguous transmission failure | `MockFailure(..., ambiguous=True, delivered=0 \| n \| None)`: none, some or all of the call reached the simulated printer |
| Close failures | `close_failure=MockFailure(...)` |
| Write-only transports | `reading=Support.UNSUPPORTED` (or `UNKNOWN`) |
| Cleanup verification | `calls`, `is_open`, `closed`, `unused_writes`, `unused_reads` |
| Factory injection | `MockTransportFactory(*transports)` hands them out in order, records `requests` (address and timeouts) and raises `RuntimeError` on an unexpected extra connection |

The mock follows the connection rule above for the `submission` of the errors it raises. It
is not thread-safe.

## TCP transport

Status: **implemented, tested with socket doubles and local loopback servers** (issue
[#13](https://github.com/eiaro/prent/issues/13)). Not verified with any printer: loopback tests
establish the transport's behaviour on the operating system's TCP stack, not compatibility with a
printer, and transmitted bytes are never evidence of printing (D4-PRT). Decision 41 records the
choices below; it awaits maintainer approval.

```python
from prent.transports import TransportTimeouts, parse_connection, tcp_transport_factory

transport = tcp_transport_factory(parse_connection("tcp://192.0.2.10"), TransportTimeouts())
with transport:  # resolves and connects here, not before
    accepted = transport.write(b"...")  # 1 to len(data) bytes, or raises
```

| Name | Purpose |
|---|---|
| `TcpTransport(address, timeouts=None)` | `ReadableTransport` for one `TcpAddress`; no I/O at construction. Also `address`, `timeouts`, `is_open`, `closed` |
| `tcp_transport_factory(address, timeouts)` | `TransportFactory` for `tcp://` addresses. Other schemes raise `ConfigurationError` (`NOT_STARTED`) |

**Lifecycle.** `open()` resolves the host with `socket.getaddrinfo` (any address family, TCP),
then tries each resolved address in the resolver's order until one connects. The transport
counts as closed from the start of `open()` until it succeeds, so a failure leaves no socket and
nothing to reopen. One socket serves the transport until `close()`, which closes it without
lingering. There is no reconnect, retry or user-space buffering.

**Writing.** `write()` makes exactly one `socket.send()` call and returns the count the operating
system accepted; it never uses `sendall()`, which hides how much was accepted when it fails.
*Accepted* means queued in the operating system's send buffer: on Windows a single call can
accept many megabytes before anything reaches the peer.

**Reading.** `read(max_bytes)` makes one `recv()` call of at most `min(max_bytes, 65536)`
bytes. End of stream raises `TransportConnectionError`. `reading` is `SUPPORTED` because TCP
carries bytes both ways; whether a printer sends anything is the driver's concern.

**Timeouts.**

| Limit | Enforcement |
|---|---|
| `connect` | One monotonic deadline for the whole `open()`, resolution included, shared by every resolved address: never multiplied by their number. Each attempt gets the time left |
| `write` | `settimeout(write)` before each `send()`: the wait for the socket to accept a byte |
| `read` | `settimeout(read)` before each `recv()`: the wait for the first byte |

**Name resolution is not bounded.** Socket timeouts do not apply to `getaddrinfo`, and the
standard library cannot interrupt it portably. For an IPv4 address no lookup is made
(`AI_NUMERICHOST`), every operation is bounded and `capabilities.timeouts` is `SUPPORTED`. For a
host name the lookup takes as long as the operating system's resolver allows; if it ends after
the deadline, `open()` raises `TransportTimeoutError` without connecting, but it cannot return
earlier. `capabilities.timeouts` is then `UNSUPPORTED`. Use an IPv4 address where a strict
connect limit matters.

**Errors.** Every error chains the socket exception.

| Situation | Error |
|---|---|
| Resolution fails or yields no address | `TransportConnectionError` |
| Connection refused or otherwise not established | `TransportConnectionError` (the last attempt's error chained) |
| Prent's deadline or a `write`/`read` limit expires (Python `TimeoutError`) | `TransportTimeoutError` |
| Operating-system `ETIMEDOUT` (connect, write or read) | `TransportTimeoutError` |
| Reset, broken pipe, abort, not connected, network or host unreachable | `TransportConnectionError` |
| End of stream on `read` | `TransportConnectionError` |
| `send()` returns 0 | `TransportConnectionError`, `INTERRUPTED` |
| `send()` returns an impossible value (not an `int`, negative, more than offered) | `TransportContractError`, `INTERRUPTED` |
| Other `OSError` | `TransportError` |
| Closing the socket fails | `TransportError`, on the first `close()` only |

**Submission state** follows decision 35 (D11-CERT). Every `open()` failure is `NOT_STARTED`.
Afterwards an error is `NOT_STARTED` only if it is established to happen before `send()` was
first invoked on the connection (for example a `read()` failure, or a `write()` that fails in
`settimeout()`). Once `send()` has been invoked, the transport cannot know what the operating
system queued or transmitted, so every later error on the connection is `INTERRUPTED`: a
generic `OSError` or a timeout from the very first `send()`, a zero or impossible return value,
and a non-`OSError` exception inside `send()` (for example `KeyboardInterrupt`). This is not
hypothetical: on macOS (CI, loopback) a `send()` whose bytes had already reached the peer failed
with a connection reset instead of returning its partial count. The transport never reports
`COMPLETED`; `Transmission` gives the job's state.

**Limitations.**

- Name resolution for host names is not bounded (above).
- One unresponsive address (for example an IPv6 address that drops packets) can use the whole
  connect budget before the next address is tried. Attempts are sequential, not parallel.
- `close()` is not a delivery guarantee. Bytes still queued in the operating system are sent
  after `close()` returns, and if the peer sent bytes that were never read, most systems reset
  the connection on close and discard queued bytes. A driver that expects a reply should read it
  before closing.
- IPv6 addresses are not accepted in identifiers (decision 38); a host name may resolve to one.
- A refused loopback connection takes about two seconds on Windows, which retries it.
- Raw TCP has no authentication or encryption (AGENTS.md §20): anyone on the network path can
  read or alter the bytes.

## Device-file transport

Status: **implemented, tested with operating-system doubles on every platform and with a local
named pipe on Linux** (issue [#15](https://github.com/eiaro/prent/issues/15)). Not verified with
any printer or `usblp` device: a FIFO establishes the transport's behaviour on Linux
descriptors, not the behaviour of the kernel printer driver, and transmitted bytes are never
evidence of printing (D4-PRT). Decision 42 records the choices below; the maintainer approved
them before implementation (2026-12-05).

```python
from prent.transports import TransportTimeouts, device_file_transport_factory, parse_connection

transport = device_file_transport_factory(
    parse_connection("file:///dev/usb/lp0"), TransportTimeouts()
)
with transport:  # opens the device here, not before
    accepted = transport.write(b"...")  # 1 to len(data) bytes, or raises
```

| Name | Purpose |
|---|---|
| `DeviceFileTransport(address, timeouts=None)` | Write-only `Transport` for one `DeviceFileAddress`; no I/O at construction. Also `address`, `timeouts`, `is_open`, `closed`. No `read` method |
| `device_file_transport_factory(address, timeouts)` | `TransportFactory` for `file://` addresses. Other schemes raise `ConfigurationError` (`NOT_STARTED`) |

**Platform.** Linux only. `prent.transports.device_file` imports on every platform (it needs
only the standard library, and looks up Linux-only names such as `O_NONBLOCK` and
`select.poll` defensively), but constructing a transport, directly or through the factory, raises `ConfigurationError` (`NOT_STARTED`) anywhere else, before any device
I/O. The transport never changes device permissions, installs udev rules, detaches kernel
drivers or enumerates USB devices: the operator grants write access to `/dev/usb/lpN` (on many
distributions, membership of the `lp` group).

**Lifecycle.** `open()` calls `os.open()` once on the validated `/dev/usb/lpN` path with
`O_WRONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC`: write-only, non-blocking, never a controlling
terminal, never created or truncated. One file descriptor serves the transport until `close()`,
which calls `os.close()` once and never retries it (on Linux the descriptor is released even
when `close` reports an error). The transport counts as closed from the start of `open()` until
it succeeds, so a failure leaves no descriptor and nothing to reopen. There is no reopen,
reconnect, retry or user-space buffering.

**Writing.** `write()` calls `os.write()` and returns the count the device driver accepted,
as soon as it accepts any byte: a partial count is returned at once. *Accepted* means handed to
the kernel device driver, never that the printer received it. `EAGAIN` and `EWOULDBLOCK` (and
`EINTR`, which Python normally retries itself) mean that the call accepted nothing: the
transport waits with `select.poll()` for the descriptor to become writable and calls
`os.write()` again. Continuing after such a documented zero-transfer failure is not a
retransmission. An ambiguous write is never repeated.

**Timeouts.**

| Limit | Enforcement |
|---|---|
| `connect` | Checked after `os.open()` returns. An open that took longer is closed and fails as `TransportTimeoutError` (`NOT_STARTED`). `os.open()` itself is not interrupted |
| `write` | One monotonic deadline per `write()` call, shared by every wait in it and never restarted after a temporary unavailability or interruption. Each `poll()` gets the time left, rounded up to whole milliseconds |
| `read` | Not used: the transport cannot read |

`capabilities.timeouts` is **`UNSUPPORTED`**. The transport bounds every wait it controls,
without threads or processes, but Linux leaves the behaviour of `open`, `write` and `close` on
a character device to its driver, and a driver may block in them even with `O_NONBLOCK`, for
example while another process holds the device. How `usblp` behaves has not been verified on
hardware. `capabilities.reading` is `UNSUPPORTED`: the device is opened write-only, and reading
status through it is undocumented (D4-DEV), so a driver reports `SENT` (TC-ST-09, D4-SENT).

**Errors.** Every error chains the underlying exception.

| Situation | Error | `submission` |
|---|---|---|
| Not Linux (construction or factory) | `ConfigurationError` | `NOT_STARTED` |
| `os.open()` fails: device missing, access denied, busy, no such device, other `OSError` | `TransportConnectionError` | `NOT_STARTED` |
| `os.open()` reports `ETIMEDOUT`, or returns after the `connect` limit | `TransportTimeoutError` | `NOT_STARTED` |
| No byte accepted before the `write` deadline | `TransportTimeoutError` | `NOT_STARTED` if nothing can have been transferred on the descriptor yet, otherwise `INTERRUPTED` |
| `poll()` fails while waiting | `TransportError` | The connection's state, unchanged |
| Device disconnected while writing (`ENODEV`, `ENXIO`, `EPIPE`, `ESHUTDOWN`) | `TransportConnectionError` | `INTERRUPTED` |
| `os.write()` reports `ETIMEDOUT` | `TransportTimeoutError` | `INTERRUPTED` |
| Any other `os.write()` failure (`EIO`, ...) | `TransportError` | `INTERRUPTED` |
| `os.write()` returns 0 | `TransportConnectionError` | `INTERRUPTED` |
| `os.write()` returns an impossible value (`bool`, negative, more than offered, not an `int`) | `TransportContractError` | `INTERRUPTED` |
| `os.close()` fails | `TransportError`, on the first `close()` only | The connection's state |

**Submission state** follows decision 35 (D11-CERT). A temporary unavailability transfers
nothing and keeps the connection's state; anything else inside `os.write()`, including a
non-`OSError` exception such as `KeyboardInterrupt`, may follow a transfer and makes every later
error on the descriptor `INTERRUPTED`. Certainty is never downgraded afterwards. If closing the
descriptor fails after `open()` exceeded its limit, the timeout is raised with the close failure
as a note. Misuse (writing before `open()`, an empty or non-byte buffer) raises `RuntimeError`,
`ValueError` or `TypeError`. The transport never reports `COMPLETED`.

**Limitations.**

- Linux only; not verified with `usblp` or any printer (BR-HW,
  [hardware-verification.md](hardware-verification.md#device-file-transport)).
- System calls are not bounded (`timeouts=UNSUPPORTED`, above). The `connect` limit is checked
  only after `os.open()` returns.
- **Closing is not a delivery guarantee.** A non-blocking `write()` can return while the kernel
  driver is still transferring the accepted bytes to the device. Whether closing the descriptor
  then completes or discards that transfer is decided by the device driver; it is not
  documented in Prent's references and not verified for `usblp`.
- If `poll()` reports the descriptor ready (or in error) while `os.write()` keeps returning
  `EAGAIN`, the transport retries until the deadline; the wait stays bounded but may use CPU.
- No status reading through the device file (D4-DEV).
- Only `/dev/usb/lpN` paths are accepted (decision 38). Device-file access is controlled only by
  file permissions.

## Writing a concrete transport

For the USB issue (the TCP and device-file transports follow these rules):

- Implement the protocol; do not inherit from a Prent class.
- Construct without I/O. Import optional dependencies (PyUSB) lazily, so that `import prent`
  and `import prent.transports` never need them (TC-CN-07, TC-PK-05).
- Enforce every timeout, or report `timeouts` as not `SUPPORTED` and document the gap.
- Do not buffer writes in user space. Report partial writes honestly.
- Wrap `OSError` and library exceptions in `TransportError` subclasses with the cause chained.
- Report `NOT_STARTED` only when zero transfer on the connection is established.
- Never retry a write, reconnect or resend. Bounded retries of `open()` before any byte is
  written may be added only by an approved, explicit policy.
- Keep no printer-specific logic. Device-specific USB interface and endpoint choices are
  supplied by the driver.
- Test with local test servers and fakes; never with real printers by default.
