//! Bluetooth Classic SPP via a paired outgoing Windows COM port.
use crate::{transport::TransportCapabilities, Connection, Transport};
use std::{
    fs::{File, OpenOptions},
    io::{self, Read, Write},
    num::NonZeroU16,
    os::windows::{fs::OpenOptionsExt, io::AsRawHandle},
    sync::mpsc,
    time::{Duration, Instant},
};
use windows_sys::Win32::Devices::Communication::{
    GetCommState, SetCommState, SetCommTimeouts, COMMTIMEOUTS, DCB,
};
use windows_sys::Win32::System::IO::CancelSynchronousIo;

struct Serial(File, Connection);

pub(super) fn open(port: NonZeroU16, timeout: Duration) -> io::Result<Box<dyn Transport>> {
    connect_with_timeout(timeout, move || connect(port)).map(|s| Box::new(s) as Box<dyn Transport>)
}

// Windows can block in CreateFile. Only the caller can use the opened port.
// A result arriving after the timeout is dropped by the disconnected channel.
fn connect_with_timeout<T: Send + 'static>(
    timeout: Duration,
    connect: impl FnOnce() -> io::Result<T> + Send + 'static,
) -> io::Result<T> {
    let start = Instant::now();
    let (tx, rx) = mpsc::sync_channel(1);
    let worker = std::thread::Builder::new().spawn(move || {
        if start.elapsed() < timeout {
            let _ = tx.send(connect());
        } else {
            let _ = tx.send(Err(io::ErrorKind::TimedOut.into()));
        }
    })?;
    match rx.recv_timeout(timeout.saturating_sub(start.elapsed())) {
        Ok(result) => result,
        Err(mpsc::RecvTimeoutError::Disconnected) => Err(io::ErrorKind::BrokenPipe.into()),
        Err(mpsc::RecvTimeoutError::Timeout) => {
            // SAFETY: the JoinHandle owns the thread handle throughout this call.
            // Best effort: the operation may have finished or be non-cancellable.
            unsafe {
                CancelSynchronousIo(worker.as_raw_handle());
            }
            Err(io::ErrorKind::TimedOut.into())
        }
    }
}

fn connect(port: NonZeroU16) -> io::Result<Serial> {
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .share_mode(0)
        .open(format!(r"\\.\COM{port}"))?;
    let mut state = DCB {
        DCBlength: std::mem::size_of::<DCB>() as u32,
        ..Default::default()
    };
    // SAFETY: the file owns a live handle and state is a correctly sized DCB.
    unsafe {
        if GetCommState(file.as_raw_handle(), &mut state) == 0 {
            return Err(io::Error::last_os_error());
        }
        state._bitfield = 1; // fBinary only, no XON/XOFF, null stripping or handshaking.
        state.ByteSize = 8;
        state.Parity = 0;
        state.StopBits = 0;
        if SetCommState(file.as_raw_handle(), &state) == 0 {
            return Err(io::Error::last_os_error());
        }
    }
    Ok(Serial(file, Connection::Rfcomm(port)))
}

impl Serial {
    fn deadline(&self, timeout: Duration) -> io::Result<()> {
        let ms = super::positive(timeout)?
            .as_millis()
            .clamp(1, u128::from(u32::MAX - 1)) as u32;
        let limits = COMMTIMEOUTS {
            ReadIntervalTimeout: u32::MAX,
            ReadTotalTimeoutMultiplier: u32::MAX,
            ReadTotalTimeoutConstant: ms,
            WriteTotalTimeoutConstant: ms,
            WriteTotalTimeoutMultiplier: 0,
        };
        // SAFETY: both the owned port and timeout structure live through the call.
        if unsafe { SetCommTimeouts(self.0.as_raw_handle(), &limits) } == 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    }
}
impl Transport for Serial {
    fn connection(&self) -> Option<&Connection> {
        Some(&self.1)
    }
    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities { readable: true }
    }
    fn read(&mut self, b: &mut [u8], timeout: Duration) -> io::Result<usize> {
        self.deadline(timeout)?;
        match self.0.read(b)? {
            0 if !b.is_empty() => Err(io::ErrorKind::TimedOut.into()),
            n => Ok(n),
        }
    }
    fn write(&mut self, b: &[u8], timeout: Duration) -> io::Result<usize> {
        self.deadline(timeout)?;
        self.0.write(b)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn late_open_drops_the_resource_without_a_retry() {
        let (release, wait) = mpsc::channel::<()>();
        let (resource, closed) = mpsc::channel::<()>();
        let result = connect_with_timeout(Duration::from_millis(25), move || {
            let _ = wait.recv();
            Ok(resource)
        });
        assert_eq!(result.unwrap_err().kind(), io::ErrorKind::TimedOut);
        drop(release);
        assert_eq!(
            closed.recv_timeout(Duration::from_secs(2)),
            Err(mpsc::RecvTimeoutError::Disconnected)
        );
    }
}
