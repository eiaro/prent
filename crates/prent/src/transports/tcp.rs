use std::{
    io::{self, Read, Write},
    net::{IpAddr, SocketAddr, TcpStream, ToSocketAddrs},
    sync::{
        atomic::{AtomicUsize, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};

use crate::{transport::TransportCapabilities, Connection, Transport};

pub(super) struct TcpTransport {
    stream: TcpStream,
    endpoint: Connection,
}

impl TcpTransport {
    pub(super) fn open(
        endpoint: &Connection,
        host: &str,
        port: u16,
        timeout: Duration,
    ) -> io::Result<Self> {
        let start = Instant::now();
        let addresses = resolve(host, port, timeout)?;
        let mut last = io::Error::new(
            io::ErrorKind::AddrNotAvailable,
            "printer hostname resolved to no addresses",
        );
        let count = addresses.len();
        for (index, address) in addresses.into_iter().enumerate() {
            let remaining = timeout.saturating_sub(start.elapsed());
            if remaining.is_zero() {
                return Err(io::ErrorKind::TimedOut.into());
            }
            match TcpStream::connect_timeout(
                &address,
                (remaining / (count - index) as u32).max(Duration::from_nanos(1)),
            ) {
                Ok(stream) => {
                    return Ok(Self {
                        stream,
                        endpoint: endpoint.clone(),
                    })
                }
                Err(error) => last = error,
            }
        }
        Err(last)
    }
}

fn resolve(host: &str, port: u16, timeout: Duration) -> io::Result<Vec<SocketAddr>> {
    if let Ok(ip) = host.parse::<IpAddr>() {
        return Ok(vec![SocketAddr::new(ip, port)]);
    }
    if let Ok(address) = format!("[{host}]:{port}").parse::<SocketAddr>() {
        return Ok(vec![address]);
    }

    // System resolver calls cannot be cancelled. Bound the number still in flight.
    static PENDING: AtomicUsize = AtomicUsize::new(0);
    let permit = PENDING.try_update(Ordering::Relaxed, Ordering::Relaxed, |count| {
        (count < 8).then_some(count + 1)
    });
    if permit.is_err() {
        return Err(io::Error::new(
            io::ErrorKind::WouldBlock,
            "printer hostname resolver is busy",
        ));
    }
    let (tx, rx) = mpsc::sync_channel(1);
    let host = host.to_owned();
    if let Err(error) = std::thread::Builder::new()
        .name("prent-dns".into())
        .spawn(move || {
            struct Permit;
            impl Drop for Permit {
                fn drop(&mut self) {
                    PENDING.fetch_sub(1, Ordering::Relaxed);
                }
            }
            let _permit = Permit;
            let _ = tx.send(
                (host.as_str(), port)
                    .to_socket_addrs()
                    .map(|values| values.collect()),
            );
        })
    {
        PENDING.fetch_sub(1, Ordering::Relaxed);
        return Err(error);
    }
    rx.recv_timeout(timeout).map_err(|error| match error {
        mpsc::RecvTimeoutError::Timeout => io::ErrorKind::TimedOut,
        mpsc::RecvTimeoutError::Disconnected => io::ErrorKind::Other,
    })?
}

fn timed(error: io::Error) -> io::Error {
    if error.kind() == io::ErrorKind::WouldBlock {
        io::Error::new(io::ErrorKind::TimedOut, error)
    } else {
        error
    }
}

impl Transport for TcpTransport {
    fn connection(&self) -> Option<&Connection> {
        Some(&self.endpoint)
    }

    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities { readable: true }
    }

    fn write(&mut self, bytes: &[u8], timeout: Duration) -> io::Result<usize> {
        self.stream
            .set_write_timeout(Some(super::positive(timeout)?))?;
        self.stream
            .write(&bytes[..bytes.len().min(64 * 1024)])
            .map_err(timed)
    }

    fn read(&mut self, buffer: &mut [u8], timeout: Duration) -> io::Result<usize> {
        self.stream
            .set_read_timeout(Some(super::positive(timeout)?))?;
        self.stream.read(buffer).map_err(timed)
    }
}
