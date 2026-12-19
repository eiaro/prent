//! Bluetooth Classic SPP via a paired outgoing Windows COM port.
use crate::{transport::TransportCapabilities, Connection, Transport};
use std::{
    fs::{File, OpenOptions},
    io::{self, Read, Write},
    num::NonZeroU16,
    os::windows::{fs::OpenOptionsExt, io::AsRawHandle},
    sync::mpsc,
    time::Duration,
};
use windows_sys::Win32::Devices::Communication::{
    GetCommState, SetCommState, SetCommTimeouts, COMMTIMEOUTS, DCB,
};

struct Serial(File, Connection);

pub(super) fn open(port: NonZeroU16, timeout: Duration) -> io::Result<Box<dyn Transport>> {
    // A Bluetooth connection can block inside CreateFile. A late result is
    // dropped by the disconnected channel and can never transmit a job.
    let (tx, rx) = mpsc::sync_channel(1);
    std::thread::Builder::new().spawn(move || {
        let _ = tx.send(connect(port));
    })?;
    let serial = rx.recv_timeout(timeout).map_err(|e| match e {
        mpsc::RecvTimeoutError::Timeout => io::ErrorKind::TimedOut,
        mpsc::RecvTimeoutError::Disconnected => io::ErrorKind::BrokenPipe,
    })??;
    Ok(Box::new(serial))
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
