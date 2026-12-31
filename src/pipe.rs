use crate::{
    Result,
    playback::{Command, Session},
};
use serde::Deserialize;
use serde_json::json;
use std::io;

const MAX_INPUT: usize = 16384;

#[derive(Deserialize)]
struct Request {
    v: u32,
    #[serde(flatten)]
    command: Command,
}

// A single output record and a bounded input line. Poll stdin even while
// stdout is full. Only consume one frame's credit after the full line is sent.
#[derive(Default)]
struct Wire {
    input: Vec<u8>,
    record: String,
    sent: usize,
    session: Option<Session>,
}

impl Wire {
    fn feed(&mut self, bytes: &[u8]) -> Result<bool> {
        for &byte in bytes {
            if byte != b'\n' {
                if self.input.len() == MAX_INPUT {
                    return Err("control too long".into());
                }
                self.input.push(byte);
                continue;
            }
            let request: Request =
                serde_json::from_slice(&self.input).map_err(|_| "invalid control")?;
            self.input.clear();
            if request.v != 1 {
                return Err("unsupported protocol version".into());
            }
            if matches!(request.command, Command::Stop) {
                return Ok(false);
            }
            if let Some(session) = &mut self.session {
                session.apply(request.command)?;
            } else {
                self.session = Some(Session::open(request.command)?);
            }
        }
        Ok(true)
    }

    fn run(&mut self) -> Result<()> {
        loop {
            let timeout = if let Some(session) = &mut self.session {
                session.events()?;
                if self.record.is_empty()
                    && let Some(record) = session.next_record()?
                {
                    self.record = record;
                    self.record.push('\n');
                }
                Some(libc::timespec {
                    tv_sec: 0,
                    tv_nsec: session.wake_after().subsec_nanos().into(),
                })
            } else {
                None
            };
            let mut fds = [
                libc::pollfd {
                    fd: 0,
                    events: libc::POLLIN,
                    revents: 0,
                },
                libc::pollfd {
                    fd: 1,
                    events: if self.record.is_empty() {
                        0
                    } else {
                        libc::POLLOUT
                    },
                    revents: 0,
                },
            ];
            // Both descriptors remain owned by the process for its lifetime.
            let wait = timeout
                .as_ref()
                .map_or(std::ptr::null(), std::ptr::from_ref);
            if unsafe { libc::ppoll(fds.as_mut_ptr(), 2, wait, std::ptr::null()) } < 0 {
                let err = io::Error::last_os_error();
                if err.kind() == io::ErrorKind::Interrupted {
                    continue;
                }
                return Err(err.to_string());
            }
            if fds[1].revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL) != 0 {
                break;
            }
            if fds[0].revents != 0 {
                let mut bytes = [0u8; 4096];
                let n = unsafe { libc::read(0, bytes.as_mut_ptr().cast(), bytes.len()) };
                if n <= 0 || !self.feed(&bytes[..n as usize])? {
                    break;
                }
            }
            if fds[1].revents & libc::POLLOUT != 0 {
                let n = write(&self.record.as_bytes()[self.sent..]);
                if n < 0 {
                    let err = io::Error::last_os_error();
                    if matches!(
                        err.kind(),
                        io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                    ) {
                        continue;
                    }
                    break;
                }
                self.sent += n as usize;
                if self.sent == self.record.len() {
                    self.sent = 0;
                    self.record.clear();
                    if let Some(session) = &mut self.session {
                        session.flushed();
                    }
                }
            }
        }
        Ok(())
    }
}

fn write(bytes: &[u8]) -> isize {
    unsafe { libc::write(1, bytes.as_ptr().cast(), bytes.len()) }
}

pub(super) fn serve() -> Result<()> {
    // A blocked reader must not prevent stop, even during a partial frame.
    unsafe {
        if libc::isatty(1) != 0 {
            return Err("media-nvim requires an editor pipe".into());
        }
        let flags = libc::fcntl(1, libc::F_GETFL);
        if flags < 0 || libc::fcntl(1, libc::F_SETFL, flags | libc::O_NONBLOCK) < 0 {
            return Err("cannot configure helper output".into());
        }
    }
    let mut wire = Wire::default();
    wire.run().inspect_err(|message| {
        if wire.sent == 0 {
            let record = json!({"v":1, "event":"error", "message": message});
            write(format!("{record}\n").as_bytes());
        }
    })
}
