use std::{
    fs::{File, OpenOptions},
    io::{self, Read, Write},
    os::{
        fd::AsRawFd,
        unix::fs::{FileTypeExt, OpenOptionsExt},
    },
    path::Path,
    time::{Duration, Instant},
};

use crate::{transport::TransportCapabilities, Connection, Transport};

pub(super) struct DeviceFile {
    endpoint: Connection,
    file: File,
    readable: bool,
}

impl DeviceFile {
    pub(super) fn open(endpoint: &Connection, path: &Path) -> io::Result<Self> {
        if !path.metadata()?.file_type().is_char_device() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "printer path is not a character device",
            ));
        }
        let mut options = OpenOptions::new();
        options
            .write(true)
            .custom_flags(libc::O_NONBLOCK | libc::O_NOCTTY);
        let (file, read_access) = match options.read(true).open(path) {
            Ok(file) => (file, true),
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::PermissionDenied | io::ErrorKind::Unsupported
                ) || error.raw_os_error() == Some(libc::EINVAL) =>
            {
                (options.read(false).open(path)?, false)
            }
            Err(error) => return Err(error),
        };
        if !file.metadata()?.file_type().is_char_device() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "printer path is not a character device",
            ));
        }
        let protocol = usblp_protocol(&file);
        if protocol == Some(3) {
            return Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "device uses IEEE 1284.4 framing",
            ));
        }
        Ok(Self {
            endpoint: endpoint.clone(),
            readable: read_access && protocol == Some(2) && nonblocking_read_supported(&file),
            file,
        })
    }
}

fn usblp_protocol(file: &File) -> Option<libc::c_int> {
    // LPIOC_GET_PROTOCOLS returns the active protocol and the supported protocol mask.
    let mut protocols = [0 as libc::c_int; 2];
    let request = libc::_IOR::<[libc::c_int; 2]>(b'P' as u32, 2);
    // The writable array matches the Linux usblp ioctl ABI.
    let result = unsafe { libc::ioctl(file.as_raw_fd(), request as _, protocols.as_mut_ptr()) };
    (result == 0).then_some(protocols[0])
}

fn nonblocking_read_supported(file: &File) -> bool {
    // A zero-length nonblocking read distinguishes a quirk-disabled input pipe
    // without consuming data. usblp returns EINVAL when bidirectional I/O is disabled.
    let mut empty: [u8; 0] = [];
    // The pointer is valid for the zero-byte read.
    let result = unsafe { libc::read(file.as_raw_fd(), empty.as_mut_ptr().cast(), 0) };
    result >= 0 || io::Error::last_os_error().kind() == io::ErrorKind::WouldBlock
}

fn wait(file: &File, events: libc::c_short, start: Instant, timeout: Duration) -> io::Result<()> {
    loop {
        let remaining = super::positive(timeout.saturating_sub(start.elapsed()))?;
        let milliseconds = remaining.as_millis().clamp(1, i32::MAX as u128) as i32;
        let mut descriptor = libc::pollfd {
            fd: file.as_raw_fd(),
            events,
            revents: 0,
        };
        // poll borrows one initialized descriptor for the duration of this call.
        let result = unsafe { libc::poll(&mut descriptor, 1, milliseconds) };
        if result == 0 {
            continue;
        }
        if result < 0 {
            let error = io::Error::last_os_error();
            if error.kind() != io::ErrorKind::Interrupted {
                return Err(error);
            }
            continue;
        }
        if descriptor.revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL) != 0 {
            return Err(io::Error::new(
                io::ErrorKind::NotConnected,
                "printer device is unavailable",
            ));
        }
        if descriptor.revents & events != 0 {
            return Ok(());
        }
    }
}

fn transfer(
    file: &mut File,
    events: libc::c_short,
    start: Instant,
    timeout: Duration,
    mut io: impl FnMut(&mut File) -> io::Result<usize>,
) -> io::Result<usize> {
    loop {
        wait(file, events, start, timeout)?;
        match io(file) {
            Err(error) if error.kind() == io::ErrorKind::WouldBlock => {}
            result => return result,
        }
    }
}

impl Transport for DeviceFile {
    fn connection(&self) -> Option<&Connection> {
        Some(&self.endpoint)
    }

    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities {
            readable: self.readable,
        }
    }

    fn write(&mut self, bytes: &[u8], timeout: Duration) -> io::Result<usize> {
        if bytes.is_empty() {
            return Ok(0);
        }
        let start = Instant::now();
        let count = transfer(&mut self.file, libc::POLLOUT, start, timeout, |file| {
            file.write(bytes)
        })?;
        // A nonblocking usblp write can return while an URB is queued. Give
        // the driver time to finish before this connection can be dropped.
        wait(&self.file, libc::POLLOUT, start, timeout)?;
        Ok(count)
    }

    fn read(&mut self, buffer: &mut [u8], timeout: Duration) -> io::Result<usize> {
        if !self.readable {
            return Err(io::ErrorKind::Unsupported.into());
        }
        if buffer.is_empty() {
            return Ok(0);
        }
        transfer(
            &mut self.file,
            libc::POLLIN,
            Instant::now(),
            timeout,
            |file| file.read(buffer),
        )
    }
}
