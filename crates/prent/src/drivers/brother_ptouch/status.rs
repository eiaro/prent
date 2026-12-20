use super::{
    Error, Family::*, MediaTracking, PreparedJob, PrintResult, PrinterStatus, Profile, StatusMode,
    Transport, PROFILES,
};
use crate::{
    status::{LoadedMedia, PrinterCondition as C, PrinterState},
    transport::{write_all, PRINT_PROGRESS_TIMEOUT},
    PrintOutcome,
};
use std::{
    io,
    time::{Duration, Instant},
};

pub(super) struct Packet {
    pub status: PrinterStatus,
    event: u8,
    kind: u8,
    printing: bool,
}

fn read(
    t: &mut dyn Transport,
    p: &Profile,
    start: Instant,
    budget: Duration,
    timeout: Duration,
) -> Result<Packet, Error> {
    let mut data = [0; 32];
    let mut rest = &mut data[..];
    while !rest.is_empty() {
        let left = budget.saturating_sub(start.elapsed());
        if left.is_zero() {
            return Err(Error::Transport(io::ErrorKind::TimedOut.into()));
        }
        let n = match t.read(rest, left.min(timeout)) {
            Ok(0) => return Err(Error::Transport(io::ErrorKind::UnexpectedEof.into())),
            Ok(n) => n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) if e.kind() == io::ErrorKind::TimedOut && left > timeout => continue,
            Err(e) => return Err(Error::Transport(e)),
        };
        rest = rest
            .get_mut(n..)
            .ok_or_else(|| Error::Protocol("invalid read count".into()))?;
    }
    if data[..4] != [0x80, 32, b'B', b'0'] || data[5] != b'0' {
        return Err(Error::Protocol("invalid P-touch status header".into()));
    }
    let model_ok = if p.codes.is_empty() {
        data[4] != 0 && !PROFILES.iter().any(|other| other.codes.contains(&data[4]))
    } else {
        p.codes.contains(&data[4])
    };
    if !model_ok {
        return Err(Error::Protocol(format!(
            "unexpected status model for {}",
            p.id
        )));
    }
    let event = data[18];
    let mut status = PrinterStatus::new(match (event, data[19], data[20], data[21]) {
        (0 | 6, 0, 0, 0) => PrinterState::Ready,
        (0 | 6, 1, _, _) | (0 | 6, 0, 0, 1) => PrinterState::Busy,
        _ => PrinterState::Unknown,
    });
    if data[10] != 0 && matches!(data[11], 1 | 3) {
        status.loaded_media = Some(LoadedMedia {
            width_mm: data[10],
            tracking: MediaTracking::Continuous,
            length_mm: None,
        });
    }
    for (field, flags) in [(1, data[8]), (2, data[9])] {
        for bit in 0..8 {
            let mask = 1 << bit;
            if flags & mask == 0 {
                continue;
            }
            status.conditions.push(match (field, mask) {
                (1, 1) => C::NoMedia,
                (1, 4) if p.family != P300Bt => C::CutterJam,
                (2, 1) => C::WrongMedia,
                (2, 16) => C::CoverOpen,
                (2, 2 | 8) if p.family == P900 => C::BufferFull,
                (2, 4) if p.family == P900 => C::CommunicationError,
                (2, 128) if p.family == P900 => C::SystemError,
                _ => C::Unknown { field, mask },
            });
        }
    }
    if p.family == P900 && data[7] != 0 {
        status.conditions.push(C::Unknown {
            field: 7,
            mask: data[7],
        });
    }
    if event == 2 && status.conditions.is_empty() {
        status.conditions.push(C::UnspecifiedPrinterError);
    }
    if event == 4 {
        status.conditions.push(C::PoweredOff);
    }
    if !status.conditions.is_empty() {
        status.state = PrinterState::Fault;
    }
    Ok(Packet {
        event,
        status,
        kind: data[11],
        printing: data[19..22] == [1, 0, 0],
    })
}

pub(super) fn query(
    t: &mut dyn Transport,
    p: &Profile,
    timeout: Duration,
) -> Result<Packet, Error> {
    if p.status_mode == StatusMode::NotificationsOnly || !t.capabilities().readable {
        return Err(Error::StatusUnavailable);
    }
    write_all(t, b"\x1biS", timeout)?;
    let start = Instant::now();
    loop {
        let packet = read(t, p, start, timeout, timeout)?;
        if packet.event == 0 || packet.status.state == PrinterState::Fault {
            return Ok(packet);
        }
        if !matches!(packet.event, 5 | 6) {
            return Err(Error::Protocol("unexpected P-touch reply".into()));
        }
    }
}

pub(super) fn preflight(
    t: &mut dyn Transport,
    p: &Profile,
    j: &PreparedJob,
    timeout: Duration,
) -> Result<(), Error> {
    if p.status_mode == StatusMode::NotificationsOnly
        || (!t.capabilities().readable && p.family != P300Bt)
    {
        return Ok(());
    }
    let tape = p.tape(j.media())?;
    for _ in 0..if p.family == P300Bt { 2 } else { 1 } {
        let packet = query(t, p, timeout)?;
        if packet.status.state != PrinterState::Ready {
            return Err(Error::Protocol(format!(
                "P-touch not ready: {:?}",
                packet.status
            )));
        }
        if !packet
            .status
            .loaded_media
            .is_some_and(|m| m.width_mm == tape.width)
            || (p.family == P300Bt && packet.kind != 1)
        {
            return Err(Error::Protocol("wrong P-touch cassette".into()));
        }
    }
    Ok(())
}

// The prepared print-information record carries the exact column count.
// Read it before transmission so malformed metadata cannot make a job ambiguous.
fn completion_budget(p: &Profile, payload: &[u8]) -> Result<Duration, Error> {
    let info = payload
        .windows(3)
        .position(|bytes| bytes == b"\x1biz")
        .and_then(|pos| payload.get(pos + 7..pos + 11))
        .ok_or(Error::IncompatibleJob)?;
    let columns = u32::from_le_bytes(info.try_into().unwrap());
    let dots = u64::from(columns) + 2 * u64::from(p.margin_dots());
    // 25,400 micrometres/inch. Allow three times the nominal duration
    // (P900 battery operation can drop from 60 to 20 mm/s), plus the
    // normal progress allowance for startup, finishing and pauses.
    let millis = (dots * 25_400 * 3).div_ceil(u64::from(p.dpi()) * u64::from(p.max_mm_per_second));
    Ok(PRINT_PROGRESS_TIMEOUT + Duration::from_millis(millis))
}

pub(super) fn submit(
    t: &mut dyn Transport,
    p: &Profile,
    j: &PreparedJob,
    timeout: Duration,
) -> Result<PrintResult, Error> {
    let budget = completion_budget(p, j.payload())?;
    write_all(t, j.payload(), timeout)?;
    if !t.capabilities().readable {
        return Ok(PrintResult::sent());
    }
    let start = Instant::now();
    let mut printing = false;
    loop {
        let packet = read(t, p, start, budget, timeout)?;
        if packet.status.state == PrinterState::Fault {
            return Ok(PrintResult {
                outcome: PrintOutcome::Failed,
                detail: Some(Error::Protocol(format!(
                    "P-touch fault: {:?}",
                    packet.status.conditions
                ))),
            });
        }
        match packet.event {
            6 if packet.printing && !printing => {
                printing = true;
            }
            1 if (printing && packet.printing) || p.family != P300Bt => break,
            5 | 6 => (),
            _ => return Err(Error::Protocol("unexpected P-touch print event".into())),
        }
    }
    // Completion is already established. Preserve any separate teardown failure.
    let detail = if p.family == P300Bt {
        finish(t, p, timeout).err()
    } else {
        None
    };
    Ok(PrintResult {
        outcome: PrintOutcome::Printed,
        detail,
    })
}

fn finish(t: &mut dyn Transport, p: &Profile, timeout: Duration) -> Result<(), Error> {
    let packet = read(t, p, Instant::now(), timeout, timeout)?;
    if packet.event != 6 || packet.status.state != PrinterState::Ready {
        return Err(Error::Protocol(format!(
            "expected reception-ready phase: {:?}",
            packet.status
        )));
    }
    // Observed OEM session trailer. Its further effects are undocumented.
    write_all(t, b"\x1bia\xff", timeout)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::drivers::brother_ptouch::lookup;

    #[test]
    fn print_time_scales_with_columns_without_capping_long_jobs() {
        for (model, columns, expected_ms) in [
            ("PT-H500", 7058, 129_992),
            ("PT-P710BT", 7058, 179_987),
            ("PT-P900", 14145, 80_000),
            ("PT-P910BT", 14145, 179_998),
            ("PT-P300BT", 20000, 454_519),
        ] {
            let p = lookup(model).unwrap();
            let budget = |n: u32| {
                let mut info = b"\x1biz\x84\0\x09\0".to_vec();
                info.extend(n.to_le_bytes());
                completion_budget(p, &info).unwrap()
            };
            assert_eq!(
                budget(columns),
                Duration::from_millis(expected_ms),
                "{model}"
            );
            assert!(budget(columns) > budget(160));
            assert!(budget(u32::MAX) > budget(columns));
        }
    }
}
