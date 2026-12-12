use std::{
    io,
    time::{Duration, Instant},
};

use crate::{
    status::{LoadedMedia, PrinterCondition as C, PrinterState},
    transport::{write_all, PRINT_PROGRESS_TIMEOUT},
    Error, MediaTracking, PrinterStatus, Transport,
};

use super::{Profile, Stock};

const REQUEST: &[u8] = b"\x1biS";

#[derive(Clone, Copy)]
pub(in crate::drivers::brother_ql) enum Layout {
    V6 {
        in_use: bool,
        fan: bool,
        cover: bool,
    },
    Ql600,
    Ql800,
    Ql1100,
}

#[derive(PartialEq, Eq)]
pub(in crate::drivers::brother_ql) enum Event {
    Reply,
    Completed,
    Error,
    PoweredOff,
    Notification,
    Phase,
    Other,
}

pub(in crate::drivers::brother_ql) struct Packet {
    pub event: Event,
    pub status: PrinterStatus,
    pub receiving: bool,
    printing: bool,
    notification: u8,
}

impl Layout {
    fn conditions(self, one: u8, two: u8) -> Vec<C> {
        let mut conditions = Vec::new();
        for (field, byte) in [(1, one), (2, two)] {
            for bit in 0..8 {
                let mask = 1 << bit;
                if byte & mask == 0 {
                    continue;
                }
                conditions.push(match (field, bit, self) {
                    (1, 0, _) => C::NoMedia,
                    (1, 1, Self::Ql1100) => C::Unknown { field, mask },
                    (1, 1, _) => C::EndOfMedia,
                    (1, 2, _) => C::CutterJam,
                    (1, 4, Self::V6 { in_use: true, .. } | Self::Ql600 | Self::Ql800) => C::InUse,
                    (1, 5, Self::Ql600 | Self::Ql800 | Self::Ql1100) => C::PoweredOff,
                    (1, 7, Self::V6 { fan: true, .. }) => C::FanFault,
                    (2, 0, _) => C::WrongMedia,
                    (2, 1, Self::Ql600 | Self::Ql800 | Self::Ql1100) => C::BufferFull,
                    (2, 2, _) => C::CommunicationError,
                    (2, 4, Self::V6 { cover: false, .. }) => C::Unknown { field, mask },
                    (2, 4, _) => C::CoverOpen,
                    (2, 6, _) => C::FeedError,
                    (2, 7, _) => C::SystemError,
                    _ => C::Unknown { field, mask },
                });
            }
        }
        conditions
    }

    fn media(self, data: &[u8; 32]) -> Option<LoadedMedia> {
        let kind = match self {
            Self::Ql600 | Self::Ql800 => data[11] ^ 0x40,
            Self::V6 { .. } | Self::Ql1100 => data[11],
        };
        let tracking = match kind {
            0x0a => MediaTracking::Continuous,
            0x0b => MediaTracking::Gap,
            _ => return None,
        };
        Some(LoadedMedia {
            width_mm: data[10],
            length_mm: (tracking == MediaTracking::Gap).then_some(data[17]),
            tracking,
        })
    }
}

fn decode(layout: Layout, profile: &Profile, data: &[u8; 32]) -> Result<Packet, Error> {
    if data[..3] != [0x80, 0x20, 0x42] {
        return Err(Error::Protocol("invalid Brother status header".into()));
    }
    if data[3..5] != profile.status_code {
        return Err(Error::Protocol(format!(
            "Brother status model code does not match {}",
            profile.id
        )));
    }
    let event = match data[18] {
        0 => Event::Reply,
        1 => Event::Completed,
        2 => Event::Error,
        4 => Event::PoweredOff,
        5 => Event::Notification,
        6 => Event::Phase,
        _ => Event::Other,
    };
    let mut conditions = layout.conditions(data[8], data[9]);
    if event == Event::Error && conditions.is_empty() {
        conditions.push(C::UnspecifiedPrinterError);
    }
    if event == Event::PoweredOff && !conditions.contains(&C::PoweredOff) {
        conditions.push(C::PoweredOff);
    }
    if [data[10], data[11], data[17]] == [0, 0, 0] && !conditions.contains(&C::NoMedia) {
        conditions.push(C::NoMedia);
    }
    let fault = !conditions.is_empty();
    let cooling = event == Event::Notification && data[22] == 3;
    if cooling {
        conditions.push(C::Cooling);
    }
    let receiving = data[19..22] == [0, 0, 0];
    let state = if conditions.contains(&C::PoweredOff) {
        PrinterState::Offline
    } else if fault {
        PrinterState::Fault
    } else if data[19] == 1 || cooling {
        PrinterState::Busy
    } else if receiving {
        PrinterState::Ready
    } else {
        PrinterState::Unknown
    };
    Ok(Packet {
        event,
        receiving,
        printing: data[19..22] == [1, 0, 0],
        notification: data[22],
        status: PrinterStatus {
            state,
            message: None,
            loaded_media: layout.media(data),
            conditions,
        },
    })
}

const SETTLE_WINDOW: Duration = Duration::from_millis(200);

/// Preserve partial packets across individual read timeouts. Only a fully
/// decoded status packet can influence the print progress deadline.
#[derive(Default)]
struct StatusReader {
    data: [u8; 32],
    used: usize,
}

enum ReadStatus {
    Packet(Packet),
    Partial,
    Idle,
}

impl StatusReader {
    fn read(
        &mut self,
        transport: &mut dyn Transport,
        layout: Layout,
        profile: &Profile,
        timeout: Duration,
    ) -> Result<ReadStatus, Error> {
        let pending = &mut self.data[self.used..];
        match transport.read(pending, timeout) {
            Ok(0) => return Err(Error::Transport(io::ErrorKind::UnexpectedEof.into())),
            Ok(count) if count <= pending.len() => self.used += count,
            Ok(_) => return Err(Error::Protocol("invalid status read count".into())),
            Err(error) if error.kind() == io::ErrorKind::TimedOut => return Ok(ReadStatus::Idle),
            Err(error) => return Err(Error::Transport(error)),
        }
        if self.used != self.data.len() {
            return Ok(ReadStatus::Partial);
        }
        self.used = 0;
        decode(layout, profile, &self.data).map(ReadStatus::Packet)
    }
}

fn remaining(start: Instant, timeout: Duration, now: Instant) -> Duration {
    timeout.saturating_sub(now - start)
}

fn timed_out(message: &'static str) -> Error {
    Error::Transport(io::Error::new(io::ErrorKind::TimedOut, message))
}

#[derive(Default)]
struct PageProgress {
    printing: bool,
    cooling_started: bool,
    cooling_finished: bool,
    completed: bool,
}

impl PageProgress {
    fn advance(&mut self, packet: &Packet) -> bool {
        // At most one of each documented milestone per page may extend the
        // budget. Duplicate packets and cycling notifications cannot sustain it.
        let milestone = match packet.event {
            Event::Completed => &mut self.completed,
            Event::Phase if packet.printing && !self.completed => &mut self.printing,
            Event::Notification if packet.notification == 3 && !self.completed => {
                &mut self.cooling_started
            }
            Event::Notification
                if packet.notification == 4 && self.cooling_started && !self.completed =>
            {
                &mut self.cooling_finished
            }
            _ => return false,
        };
        !std::mem::replace(milestone, true)
    }
}

pub(in crate::drivers::brother_ql) enum PageOutcome {
    Completed { clean: bool },
    Fault(PrinterStatus),
}

pub(in crate::drivers::brother_ql) fn await_page(
    transport: &mut dyn Transport,
    layout: Layout,
    profile: &Profile,
    timeout: Duration,
    now: impl Fn() -> Instant,
) -> Result<PageOutcome, Error> {
    let mut reader = StatusReader::default();
    let mut milestones = PageProgress::default();
    let mut progress = now();
    let mut clean = true;
    loop {
        let budget = remaining(progress, PRINT_PROGRESS_TIMEOUT, now()).min(timeout);
        if budget.is_zero() {
            return Err(timed_out(
                "no printer progress while awaiting Brother page completion",
            ));
        }
        let ReadStatus::Packet(packet) = reader.read(transport, layout, profile, budget)? else {
            continue;
        };
        if is_fault(&packet.status) {
            return Ok(PageOutcome::Fault(packet.status));
        }
        if packet.event == Event::Completed && milestones.completed {
            clean = false;
        }
        if milestones.completed && packet.event == Event::Phase && packet.receiving {
            return Ok(PageOutcome::Completed { clean });
        }
        if milestones.advance(&packet) {
            progress = now();
        }
    }
}

pub(in crate::drivers::brother_ql) fn settle(
    transport: &mut dyn Transport,
    layout: Layout,
    profile: &Profile,
    timeout: Duration,
) -> Result<PageOutcome, Error> {
    let start = Instant::now();
    let mut reader = StatusReader::default();
    let mut clean = true;
    loop {
        let left = remaining(start, SETTLE_WINDOW, Instant::now());
        if left.is_zero() {
            break;
        }
        match reader.read(transport, layout, profile, timeout.min(left))? {
            ReadStatus::Packet(packet) if is_fault(&packet.status) => {
                return Ok(PageOutcome::Fault(packet.status))
            }
            ReadStatus::Packet(packet) => {
                clean &= packet.event != Event::Completed
                    && (packet.event != Event::Phase || packet.receiving)
                    && packet.status.state != PrinterState::Busy;
            }
            ReadStatus::Idle if left <= timeout => break,
            ReadStatus::Idle | ReadStatus::Partial => {}
        }
    }
    // An incomplete packet at the boundary is not evidence of a printer error.
    Ok(PageOutcome::Completed { clean })
}

pub(in crate::drivers::brother_ql) fn query(
    transport: &mut dyn Transport,
    layout: Layout,
    profile: &Profile,
    timeout: Duration,
) -> Result<PrinterStatus, Error> {
    if !transport.capabilities().readable {
        return Err(Error::StatusUnavailable);
    }
    let start = Instant::now();
    write_all(transport, REQUEST, timeout)?;
    let mut reader = StatusReader::default();
    loop {
        let left = remaining(start, timeout, Instant::now());
        if left.is_zero() {
            return Err(timed_out("no reply to Brother status request"));
        }
        if let ReadStatus::Packet(packet) = reader.read(transport, layout, profile, left)? {
            if packet.event == Event::Reply || is_fault(&packet.status) {
                return Ok(packet.status);
            }
        }
    }
}

pub(in crate::drivers::brother_ql) fn tracks_submission(transport: &dyn Transport) -> bool {
    // Raw TCP and usblp do not have verified per-page completion semantics.
    !matches!(
        transport.connection(),
        Some(crate::Connection::Tcp { .. } | crate::Connection::DeviceFile(_))
    ) && transport.capabilities().readable
}

pub(in crate::drivers::brother_ql) fn is_fault(status: &PrinterStatus) -> bool {
    matches!(status.state, PrinterState::Fault | PrinterState::Offline)
}

pub(in crate::drivers::brother_ql) fn validate_media(
    stock: Stock,
    status: &PrinterStatus,
) -> Result<(), Error> {
    let media = status
        .loaded_media
        .ok_or_else(|| Error::Protocol("printer reports no identifiable loaded media".into()))?;
    let expected_length = (stock.status_length != 0).then_some(stock.status_length);
    let tracks = if stock.length == 0 {
        MediaTracking::Continuous
    } else {
        MediaTracking::Gap
    };
    if media.tracking != tracks
        || media.width_mm != stock.wire_width
        || media.length_mm != expected_length
    {
        return Err(Error::Protocol(format!(
            "loaded media {:?} {} × {:?} mm does not match {}",
            media.tracking, media.width_mm, media.length_mm, stock.id,
        )));
    }
    Ok(())
}

pub(in crate::drivers::brother_ql) fn fault(status: &PrinterStatus) -> Error {
    Error::Protocol(format!(
        "Brother printer reports {:?}: {:?}",
        status.state, status.conditions
    ))
}

#[cfg(test)]
mod tests {
    use std::cell::Cell;

    use super::*;
    use crate::drivers::brother_ql::lookup;
    use crate::transport::TransportCapabilities;

    struct TimedStatus<'a> {
        clock: &'a Cell<Instant>,
        events: std::collections::VecDeque<(Duration, Option<Vec<u8>>)>,
        read_limits: Vec<Duration>,
    }

    impl Transport for TimedStatus<'_> {
        fn capabilities(&self) -> TransportCapabilities {
            TransportCapabilities { readable: true }
        }

        fn write(&mut self, _: &[u8], _: Duration) -> io::Result<usize> {
            unreachable!("status reader should never write")
        }

        fn read(&mut self, buffer: &mut [u8], timeout: Duration) -> io::Result<usize> {
            self.read_limits.push(timeout);
            let (delay, packet) = self.events.pop_front().unwrap_or((timeout, None));
            if delay > timeout {
                self.events.push_front((delay - timeout, packet));
                self.clock.set(self.clock.get() + timeout);
                return Err(io::ErrorKind::TimedOut.into());
            }
            self.clock.set(self.clock.get() + delay);
            let packet = packet.ok_or(io::ErrorKind::TimedOut)?;
            buffer[..packet.len()].copy_from_slice(&packet);
            Ok(packet.len())
        }
    }

    fn packet(event: u8, phase: u8, notification: u8) -> Vec<u8> {
        let mut packet = vec![0; 32];
        packet[..5].copy_from_slice(b"\x80\x20B45");
        packet[10] = 62;
        packet[11] = 0x0a;
        packet[18] = event;
        packet[19] = phase;
        packet[22] = notification;
        packet
    }

    #[test]
    fn printing_and_cooling_extend_page_deadline_past_individual_reads() {
        let (family, profile) = lookup("QL-700").unwrap();
        let start = Instant::now();
        let clock = Cell::new(start);
        let mut printing = packet(6, 1, 0);
        let printing_tail = printing.split_off(7);
        let mut transport = TimedStatus {
            clock: &clock,
            read_limits: vec![],
            events: [
                (Duration::from_secs(4), Some(printing)),
                (Duration::from_secs(7), Some(printing_tail)),
                (Duration::from_secs(20), Some(packet(5, 1, 3))),
                (Duration::from_secs(20), Some(packet(5, 1, 4))),
                (Duration::from_secs(20), Some(packet(1, 1, 0))),
                (Duration::from_secs(1), Some(packet(6, 0, 0))),
            ]
            .into(),
        };
        let result = await_page(
            &mut transport,
            family.status_layout(profile),
            profile,
            Duration::from_secs(5),
            || clock.get(),
        )
        .unwrap();
        assert!(matches!(result, PageOutcome::Completed { clean: true }));
        assert_eq!(clock.get() - start, Duration::from_secs(72));
    }

    #[test]
    fn silence_and_repeated_notifications_cannot_keep_a_page_alive() {
        let (family, profile) = lookup("QL-700").unwrap();
        for repeated in [false, true] {
            let start = Instant::now();
            let clock = Cell::new(start);
            let mut transport = TimedStatus {
                clock: &clock,
                read_limits: vec![],
                events: if repeated {
                    (0..20)
                        .map(|_| (Duration::from_secs(4), Some(packet(5, 1, 3))))
                        .collect()
                } else {
                    Default::default()
                },
            };
            let result = await_page(
                &mut transport,
                family.status_layout(profile),
                profile,
                Duration::from_secs(5),
                || clock.get(),
            );
            assert!(
                matches!(result, Err(Error::Transport(error)) if error.kind() == io::ErrorKind::TimedOut
                && error.to_string().contains("no printer progress"))
            );
            let seconds = if repeated { 34 } else { 30 };
            assert_eq!(clock.get() - start, Duration::from_secs(seconds));
        }
    }

    #[test]
    fn quiet_completion_requests_only_the_settle_window() {
        let (family, profile) = lookup("QL-700").unwrap();
        let clock = Cell::new(Instant::now());
        let mut transport = TimedStatus {
            clock: &clock,
            read_limits: vec![],
            events: Default::default(),
        };
        let result = settle(
            &mut transport,
            family.status_layout(profile),
            profile,
            Duration::from_secs(5),
        )
        .unwrap();
        assert!(matches!(result, PageOutcome::Completed { clean: true }));
        assert_eq!(transport.read_limits.len(), 1);
        assert!(transport.read_limits[0] <= Duration::from_millis(200));
    }
}
