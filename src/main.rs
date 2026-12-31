use media_nvim::cells::{DEFAULT_CELLS, MAX_CELLS, Surface, Viewport};
use media_nvim::engine::{DEFAULT_WORKERS, Decoder, Engine, Event, MAX_WORKERS, Size};
use serde::Deserialize;
use serde_json::json;
use std::io;
use std::path::PathBuf;
use std::time::{Duration, Instant};

const MAX_INPUT: usize = 16384;
const DEFAULT_FPS: u32 = 30;
const MAX_FPS: u32 = 30;
type Result<T> = std::result::Result<T, String>;

#[derive(Deserialize)]
struct Request {
    v: u32,
    #[serde(flatten)]
    command: Command,
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
enum Command {
    Open {
        path: PathBuf,
        cols: u32,
        rows: u32,
        workers: Option<u32>,
        #[serde(default)]
        hwdec: bool,
        fps: Option<u32>,
        cells: Option<u32>,
    },
    Pause,
    Resize {
        cols: u32,
        rows: u32,
        generation: u64,
    },
    Seek {
        seconds: i32,
        generation: u64,
    },
    Credit {
        generation: u64,
        seq: u64,
    },
    Stop,
}

fn size(view: Viewport) -> Result<Size> {
    Size::new(view.columns(), view.rows() * 2)
}

struct Session {
    engine: Engine,
    view: Viewport,
    cells: usize,
    fps: u32,
    workers: u8,
    decoder: Decoder,
    next_decoder_check: Instant,
    ready: bool,
    announce: bool,
    paused: bool,
    still: bool,
    ended: bool,
    state: bool,
    end: bool,
    seeking: bool,
    queued_seek: i32,
    generation: u64,
    seq: u64,
    debt: Option<(u64, u64)>,
    next: Instant,
    conversion_us: u64,
    peak_bytes: usize,
}

impl Session {
    fn open(command: Command) -> Result<Self> {
        let Command::Open {
            path,
            cols,
            rows,
            workers,
            hwdec,
            fps,
            cells,
        } = command
        else {
            return Err("expected open".into());
        };
        let workers = workers
            .unwrap_or(DEFAULT_WORKERS.into())
            .min(MAX_WORKERS.into()) as u8;
        let fps = fps.unwrap_or(DEFAULT_FPS).min(MAX_FPS);
        if workers == 0 || fps == 0 {
            return Err("workers and fps must be positive".into());
        }
        let cells = (cells.unwrap_or(DEFAULT_CELLS as u32) as usize).min(MAX_CELLS);
        let view = Viewport::fit(cols, rows, cells)?;
        let decoder = if hwdec {
            Decoder::AutoCopy
        } else {
            Decoder::Software
        };
        let engine = Engine::open(
            &path,
            size(view)?,
            workers,
            decoder,
            std::env::var_os("MEDIA_NVIM_NULL_AUDIO").is_some(),
        )?;
        Ok(Self {
            engine,
            view,
            cells,
            fps,
            workers,
            decoder,
            next_decoder_check: Instant::now(),
            ready: false,
            announce: false,
            paused: false,
            still: false,
            ended: false,
            state: false,
            end: false,
            seeking: false,
            queued_seek: 0,
            generation: 1,
            seq: 0,
            debt: None,
            next: Instant::now(),
            conversion_us: 0,
            peak_bytes: 0,
        })
    }

    fn seek(&mut self, seconds: i32) -> Result<()> {
        if self.seeking {
            self.queued_seek = self.queued_seek.saturating_add(seconds);
        } else {
            self.engine.seek(seconds as f64)?;
            self.seeking = true;
        }
        Ok(())
    }

    fn apply(&mut self, command: Command, writing_frame: bool) -> Result<()> {
        if !self.ready {
            return Err("wait for ready".into());
        }
        match command {
            Command::Credit { generation, seq } => {
                if !writing_frame && self.debt == Some((generation, seq)) {
                    self.debt = None;
                }
            }
            Command::Pause => {
                self.paused = !self.paused;
                self.engine.pause(self.paused)?;
                self.state = true;
            }
            Command::Resize {
                cols,
                rows,
                generation,
            } if generation > self.generation => {
                self.view = Viewport::fit(cols, rows, self.cells)?;
                self.engine.resize(size(self.view)?);
                self.generation = generation;
                self.state = true;
            }
            Command::Seek {
                seconds,
                generation,
            } if generation > self.generation => {
                if seconds == 0 {
                    return Err("zero seek".into());
                }
                self.generation = generation;
                self.state = true;
                self.seek(seconds)?;
            }
            Command::Seek { .. } | Command::Resize { .. } => {}
            _ => return Err("unexpected operation".into()),
        }
        Ok(())
    }

    fn events(&mut self) -> Result<()> {
        while let Some(event) = self.engine.poll()? {
            match event {
                Event::Playing => {
                    if !self.ready {
                        self.still = self
                            .engine
                            .property(c"current-tracks/video/image")
                            .as_deref()
                            == Some("yes");
                        self.ready = true;
                        self.announce = true;
                    }
                    // Serialize seek/restart pairs. No intermediate restart
                    // may paint the generation of a newer queued seek.
                    self.seeking = false;
                    let queued = std::mem::take(&mut self.queued_seek);
                    if queued != 0 {
                        self.seek(queued)?;
                    }
                }
                Event::Paused(paused) => self.paused = paused,
                Event::Ended(ended) => {
                    self.ended = ended;
                    self.end = ended;
                }
            }
            self.state = true;
        }
        Ok(())
    }

    fn next_record(&mut self) -> Result<Option<String>> {
        if !self.ready {
            return Ok(None);
        }
        if std::mem::take(&mut self.announce) {
            return Ok(Some(
                json!({
                    "v":1,"event":"ready","generation":self.generation,
                    "cols":self.view.columns(),"rows":self.view.rows(),"workers":self.workers,
                    "fps":self.fps,"cells":self.cells,"hwdec_requested":self.decoder.option(),
                    "hwdec":self.engine.property(c"hwdec-current"),
                    "renderer":"sw","still":self.still,"audio":self.engine.property(c"current-ao"),
                })
                .to_string(),
            ));
        }
        // A backend selected at startup can fall back during playback.
        let recheck = !self.still && !self.paused && Instant::now() >= self.next_decoder_check;
        if std::mem::take(&mut self.state) || recheck {
            self.next_decoder_check = Instant::now() + Duration::from_secs(1);
            return Ok(Some(
                json!({"v":1,"event":"state","generation":self.generation,
                "cols":self.view.columns(),"rows":self.view.rows(),"paused":self.paused,
                "ended":self.ended,"seeking":self.seeking,
                "hwdec":self.engine.property(c"hwdec-current")})
                .to_string(),
            ));
        }
        if std::mem::take(&mut self.end) {
            return Ok(Some(
                json!({"v":1,"event":"end","generation":self.generation}).to_string(),
            ));
        }
        if self.seeking || self.debt.is_some() || Instant::now() < self.next {
            return Ok(None);
        }
        let Some(frame) = self.engine.take_frame() else {
            return Ok(None);
        };
        let start = Instant::now();
        let drawing = self.view.draw(Surface {
            width: frame.width(),
            height: frame.height(),
            stride: frame.stride,
            rgb0: frame.rgb0(),
        })?;
        self.conversion_us += start.elapsed().as_micros() as u64;
        self.seq += 1;
        self.debt = Some((self.generation, self.seq));
        self.next = start + Duration::from_secs_f64(1. / self.fps as f64);
        self.peak_bytes = self.peak_bytes.max(drawing.len());
        Ok(Some(format!(
            "F {} {}\t{}",
            self.generation, self.seq, drawing
        )))
    }
}

impl Drop for Session {
    fn drop(&mut self) {
        if std::env::var_os("MEDIA_NVIM_STATS").is_some() {
            let stats = self.engine.stats();
            eprintln!(
                "{}",
                json!({"updates":stats.updates,"replaced":stats.replaced,
                "render_us":stats.render_us,"conversion_us":self.conversion_us,
                "frames":self.seq,"peak_drawing_bytes":self.peak_bytes,
                "video_workers":self.engine.property(c"vd-lavc-threads"),
                "audio_workers":self.engine.property(c"ad-lavc-threads"),
                "scaler_workers":self.engine.property(c"zimg-threads")})
            );
        }
    }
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
                session.apply(request.command, self.record.starts_with("F "))?;
            } else {
                self.session = Some(Session::open(request.command)?);
            }
        }
        Ok(true)
    }

    fn run(&mut self) -> Result<()> {
        loop {
            let mut timeout = None;
            if let Some(s) = &mut self.session {
                s.events()?;
                if self.record.is_empty()
                    && let Some(record) = s.next_record()?
                {
                    self.record = record;
                    self.record.push('\n');
                }
                // Wake on the actual frame deadline. Rounding each wait up
                // to a polling tick would turn a 30 fps source into ~27 fps.
                let delay = if (s.still || s.paused) && !s.seeking {
                    Duration::from_millis(50)
                } else if s.debt.is_some() {
                    Duration::from_millis(20)
                } else if let Some(remaining) = s.next.checked_duration_since(Instant::now()) {
                    remaining.min(Duration::from_millis(20))
                } else {
                    Duration::from_millis(4)
                };
                timeout = Some(libc::timespec {
                    tv_sec: 0,
                    tv_nsec: delay.subsec_nanos().into(),
                });
            }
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
                }
            }
        }
        Ok(())
    }
}

fn write(bytes: &[u8]) -> isize {
    unsafe { libc::write(1, bytes.as_ptr().cast(), bytes.len()) }
}

fn main() {
    // The editor owns the read end of this job pipe. Never wait for it
    // inside a write, including on an error during a partial frame.
    unsafe {
        if libc::isatty(1) != 0 {
            eprintln!("media-nvim requires an editor pipe");
            std::process::exit(1);
        }
        let flags = libc::fcntl(1, libc::F_GETFL);
        if flags < 0 || libc::fcntl(1, libc::F_SETFL, flags | libc::O_NONBLOCK) < 0 {
            eprintln!("cannot configure helper output");
            std::process::exit(1);
        }
    }
    let mut wire = Wire::default();
    if let Err(message) = wire.run() {
        let record = json!({"v":1, "event":"error", "message": message});
        if wire.sent == 0 {
            write(format!("{record}\n").as_bytes());
        }
        eprintln!("{message}");
        drop(wire);
        std::process::exit(1);
    }
}
