# Transport development

A Rust `TransportFactory` opens one connection within the connection budget.
An open `Transport` reads and writes bytes with per-operation timeouts and
reports whether reads are supported. A successful operation can be partial.
Drop releases the connection. Transport implementations do not interpret
printer protocols or replay ambiguous writes.

The native factory supports raw TCP, USB printer interfaces through nusb,
and Linux character devices through nonblocking I/O and polling. Device-file
read capability is checked against the active usblp protocol. See
[platform requirements](../../README.md#transport-requirements).

The default I/O timeout is 5 seconds. Submission writes refresh the
30-second progress budget on accepted bytes. Monitored Brother pages
continue after individual read timeouts and refresh the progress deadline
on valid printer milestones. The final settle window is independently
bounded to 200 milliseconds. See the
[Brother packet sequence](../reference/brother-ql/status-and-transports.md#7-implementation-in-prent).
