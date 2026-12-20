use std::{
    io,
    sync::{
        atomic::{AtomicUsize, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};

use nusb::{
    descriptors::TransferType,
    transfer::{Buffer, Bulk, Completion, Direction, In, Out},
    Device, DeviceInfo, Endpoint, MaybeFuture,
};

use crate::{transport::TransportCapabilities, Connection, Transport};

use super::NativeTransportFactory;

fn devices() -> io::Result<Vec<DeviceInfo>> {
    nusb::list_devices()
        .wait()
        .map(|devices| devices.collect())
        .map_err(io::Error::from)
}

/// USB enumeration and interface operations may block in the OS. A caller
/// can stop waiting without leaking a claim or starting unbounded workers.
fn bounded<T: Send + 'static>(
    timeout: Duration,
    task: impl FnOnce() -> io::Result<T> + Send + 'static,
) -> io::Result<T> {
    super::positive(timeout)?;
    static PENDING: AtomicUsize = AtomicUsize::new(0);
    struct Permit;
    impl Drop for Permit {
        fn drop(&mut self) {
            PENDING.fetch_sub(1, Ordering::Relaxed);
        }
    }
    PENDING
        .try_update(Ordering::Relaxed, Ordering::Relaxed, |count| {
            (count < 8).then_some(count + 1)
        })
        .map_err(|_| io::Error::new(io::ErrorKind::WouldBlock, "USB backend is busy"))?;
    let permit = Permit;
    let (tx, rx) = mpsc::sync_channel(1);
    std::thread::Builder::new()
        .name("prent-usb".into())
        .spawn(move || {
            let _permit = permit;
            let _ = tx.send(task());
        })?;
    rx.recv_timeout(timeout).map_err(|error| match error {
        mpsc::RecvTimeoutError::Timeout => io::ErrorKind::TimedOut,
        mpsc::RecvTimeoutError::Disconnected => io::ErrorKind::Other,
    })?
}

#[cfg(feature = "native-discovery")]
pub(crate) fn enumerate(timeout: Duration) -> io::Result<Vec<DeviceInfo>> {
    bounded(timeout, devices)
}

fn matches(device: &DeviceInfo, connection: &Connection) -> bool {
    if connection.usb_ids() != Some((device.vendor_id(), device.product_id())) {
        return false;
    }
    match connection {
        Connection::Usb { serial, .. } => serial
            .as_deref()
            .is_none_or(|serial| device.serial_number() == Some(serial)),
        Connection::UsbLocation { bus, address, .. } => {
            device.bus_id() == bus && device.device_address() == *address
        }
        _ => false,
    }
}

fn unique<T>(mut matching: impl Iterator<Item = T>) -> io::Result<T> {
    let device = matching
        .next()
        .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "USB printer not found"))?;
    if matching.next().is_some() {
        return Err(io::Error::new(io::ErrorKind::InvalidInput, "multiple USB printers match; select a unique serial number or use a discovered bus address"));
    }
    Ok(device)
}

#[derive(Clone, Copy)]
struct Pipes {
    interface: u8,
    alternate: u8,
    input: Option<u8>,
    output: u8,
}

fn choose(pipes: impl Iterator<Item = Pipes>) -> io::Result<Pipes> {
    let rank = |p: &Pipes| (p.input.is_none(), p.alternate);
    let mut candidates: Vec<_> = pipes.collect();
    candidates.sort_by_key(rank);
    match candidates.as_slice() {
        [] => Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "no raw USB printer interface with a bulk OUT endpoint",
        )),
        [first, rest @ ..]
            if rest.iter().any(|other| {
                other.interface != first.interface && other.input.is_some() == first.input.is_some()
            }) =>
        {
            Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "multiple equivalent USB printer interfaces; select an interface explicitly",
            ))
        }
        [first, ..] => Ok(*first),
    }
}

fn pipes(device: &Device, selected: Option<u8>) -> io::Result<Pipes> {
    let config = device.active_configuration().map_err(io::Error::other)?;
    choose(config.interface_alt_settings().filter_map(|interface| {
        let number = interface.interface_number();
        let raw_printer = interface.class() == 7
            && interface.subclass() == 1
            && matches!(interface.protocol(), 1 | 2);
        match selected {
            Some(wanted) if wanted == number && (raw_printer || interface.class() == 0xff) => {}
            None if raw_printer => {}
            _ => return None,
        }
        let mut output = None;
        let mut input = None;
        for ep in interface
            .endpoints()
            .filter(|ep| ep.transfer_type() == TransferType::Bulk)
        {
            let slot = match ep.direction() {
                Direction::In => &mut input,
                Direction::Out => &mut output,
            };
            if slot.replace(ep.address()).is_some() {
                return None;
            }
        }
        Some(Pipes {
            interface: number,
            alternate: interface.alternate_setting(),
            input,
            output: output?,
        })
    }))
}

pub(super) struct UsbTransport {
    endpoint: Connection,
    interface: nusb::Interface,
    input: Option<Endpoint<Bulk, In>>,
    output: Endpoint<Bulk, Out>,
    unread: io::Cursor<Vec<u8>>,
    write_timed_out: bool,
}

impl UsbTransport {
    pub(super) fn open(
        connection: &Connection,
        options: &NativeTransportFactory,
        timeout: Duration,
    ) -> io::Result<Self> {
        let connection = connection.clone();
        let options = options.clone();
        bounded(timeout, move || {
            Self::open_inner(connection, options, timeout)
        })
    }

    fn open_inner(
        connection: Connection,
        options: NativeTransportFactory,
        timeout: Duration,
    ) -> io::Result<Self> {
        let start = Instant::now();
        let info = unique(
            devices()?
                .into_iter()
                .filter(|device| matches(device, &connection)),
        )?;
        super::positive(timeout.saturating_sub(start.elapsed()))?;
        let device = info.open().wait().map_err(io::Error::from)?;
        let pipes = pipes(&device, options.usb_interface)?;
        super::positive(timeout.saturating_sub(start.elapsed()))?;
        let interface = match device.claim_interface(pipes.interface).wait() {
            Ok(interface) => interface,
            Err(error)
                if cfg!(target_os = "linux")
                    && options.detach_usb_kernel_driver
                    && error.kind() == nusb::ErrorKind::Busy =>
            {
                // nusb releases the claim and attempts kernel reattachment on drop.
                device
                    .detach_and_claim_interface(pipes.interface)
                    .wait()
                    .map_err(io::Error::from)?
            }
            Err(error) => return Err(io::Error::from(error)),
        };
        if interface.get_alt_setting() != pipes.alternate {
            interface
                .set_alt_setting(pipes.alternate)
                .wait()
                .map_err(io::Error::from)?;
        }
        let input = pipes
            .input
            .map(|ep| interface.endpoint(ep))
            .transpose()
            .map_err(io::Error::from)?;
        let output = interface.endpoint(pipes.output).map_err(io::Error::from)?;
        super::positive(timeout.saturating_sub(start.elapsed()))?;
        Ok(Self {
            endpoint: connection,
            interface,
            input,
            output,
            unread: io::Cursor::default(),
            write_timed_out: false,
        })
    }
}

fn completion(completion: Completion) -> io::Result<Completion> {
    completion.status.map_err(io::Error::from)?;
    Ok(completion)
}

impl Transport for UsbTransport {
    fn usb_port_status(&mut self, timeout: Duration) -> io::Result<u8> {
        use nusb::transfer::{ControlIn, ControlType, Recipient};
        super::positive(timeout)?;
        let reply = self
            .interface
            .control_in(
                ControlIn {
                    control_type: ControlType::Class,
                    recipient: Recipient::Interface,
                    request: 1,
                    value: 0,
                    index: self.interface.interface_number().into(),
                    length: 1,
                },
                timeout,
            )
            .wait()
            .map_err(io::Error::from)?;
        match reply.as_slice() {
            [byte] => Ok(*byte),
            _ => Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "invalid GET_PORT_STATUS length",
            )),
        }
    }

    fn connection(&self) -> Option<&Connection> {
        Some(&self.endpoint)
    }

    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities {
            readable: self.input.is_some(),
        }
    }

    fn write(&mut self, bytes: &[u8], timeout: Duration) -> io::Result<usize> {
        super::positive(timeout)?;
        if bytes.is_empty() {
            return Ok(0);
        }
        if self.write_timed_out {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        let bytes = &bytes[..bytes.len().min(super::USB_WRITE_LIMIT)];
        let mut buffer = self.output.allocate(bytes.len());
        buffer.extend_from_slice(bytes);
        self.output.submit(buffer);
        match self.output.wait_next_complete(timeout) {
            Some(result) => Ok(completion(result)?.actual_len),
            None => {
                self.output.cancel_all();
                self.write_timed_out = true;
                Err(io::ErrorKind::TimedOut.into())
            }
        }
    }

    fn read(&mut self, buffer: &mut [u8], timeout: Duration) -> io::Result<usize> {
        use io::Read;
        let input = self.input.as_mut().ok_or(io::ErrorKind::Unsupported)?;
        if buffer.is_empty() {
            return Ok(0);
        }
        let buffered = self.unread.read(buffer)?;
        if buffered != 0 {
            return Ok(buffered);
        }
        let start = Instant::now();
        loop {
            let remaining = super::positive(timeout.saturating_sub(start.elapsed()))?;
            if input.pending() == 0 {
                let packet = input.max_packet_size();
                let size = buffer.len().min(64 * 1024).div_ceil(packet) * packet;
                input.submit(Buffer::new(size));
            }
            let Some(result) = input.wait_next_complete(remaining) else {
                // Retain the pending read across timeout so receive bytes are never lost.
                return Err(io::ErrorKind::TimedOut.into());
            };
            let result = completion(result)?;
            if result.actual_len != 0 {
                self.unread = io::Cursor::new(result.buffer[..result.actual_len].to_vec());
                return self.unread.read(buffer);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn usb_selection_requires_unique_device() {
        assert!(unique([1, 2].into_iter()).is_err());
        assert_eq!(unique([7].into_iter()).unwrap(), 7);
        assert_eq!(
            unique(std::iter::empty::<u8>()).unwrap_err().kind(),
            io::ErrorKind::NotFound
        );
    }

    #[test]
    fn prefers_bidirectional_alternate_and_rejects_equally_ranked_interfaces() {
        let out_only = Pipes {
            interface: 1,
            alternate: 0,
            input: None,
            output: 1,
        };
        let bidi = Pipes {
            alternate: 1,
            input: Some(0x82),
            ..out_only
        };
        assert_eq!(
            choose([out_only, bidi].into_iter()).unwrap().input,
            Some(0x82)
        );
        assert!(choose(
            [
                bidi,
                Pipes {
                    interface: 2,
                    ..bidi
                }
            ]
            .into_iter()
        )
        .is_err());
    }
}
