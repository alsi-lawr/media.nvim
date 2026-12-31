//! One client, a dedicated libmpv software renderer, and one replaceable frame.
use libmpv2_sys::*;
use std::ffi::{CStr, CString, c_void};
use std::fs::File;
use std::os::fd::AsRawFd;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;
use std::ptr;
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle, Thread};
use std::time::Instant;

pub const DEFAULT_WORKERS: u8 = 1;
pub const MAX_WORKERS: u8 = 4;

#[derive(Clone, Copy)]
pub enum Decoder {
    Software,
    AutoCopy,
}

impl Decoder {
    pub fn option(self) -> &'static str {
        match self {
            Self::Software => "no",
            Self::AutoCopy => "auto-copy",
        }
    }
}

type Result<T> = std::result::Result<T, String>;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Size {
    width: usize,
    height: usize,
}

impl Size {
    pub fn new(width: usize, height: usize) -> Result<Self> {
        if !(1..=4096).contains(&width) || !(1..=4096).contains(&height) {
            return Err("invalid surface dimensions".into());
        }
        Ok(Self { width, height })
    }
}

pub struct Frame {
    size: Size,
    storage: Vec<u8>,
    offset: usize,
    pub stride: usize,
}

impl Frame {
    fn new(size: Size) -> Self {
        let stride = (size.width * 4).next_multiple_of(64);
        let storage = vec![0; stride * size.height + 63];
        let offset = storage.as_ptr().align_offset(64);
        Self {
            size,
            storage,
            offset,
            stride,
        }
    }

    pub fn width(&self) -> usize {
        self.size.width
    }
    pub fn height(&self) -> usize {
        self.size.height
    }

    /// R, G, B, unused. Do not interpret the fourth byte as alpha.
    pub fn rgb0(&self) -> &[u8] {
        &self.storage[self.offset..self.offset + self.stride * self.height()]
    }
}

fn check(code: i32) -> Result<()> {
    if code < 0 {
        // libmpv owns this static NUL-terminated description.
        return Err(unsafe { CStr::from_ptr(mpv_error_string(code)) }
            .to_string_lossy()
            .into_owned());
    }
    Ok(())
}

struct Client(*mut mpv_handle);

impl Drop for Client {
    fn drop(&mut self) {
        // Engine joins the renderer before dropping the sole client.
        unsafe { mpv_terminate_destroy(self.0) }
    }
}

impl Client {
    fn new(workers: u8, decoder: Decoder, null_audio: bool) -> Result<Self> {
        if !(1..=MAX_WORKERS).contains(&workers) {
            return Err("invalid decoder worker count".into());
        }
        let handle = unsafe { mpv_create() };
        if handle.is_null() {
            return Err("mpv_create failed".into());
        }
        let client = Client(handle);
        // Input is already open. Permit only self-contained formats, and
        // no additional libavformat protocol opens, including local files.
        let formats = "avi,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,png_pipe,jpeg_pipe,gif,apng,bmp_pipe,webp_pipe,ogg,mpeg,mpegts,flv";
        let lavf = format!(
            "protocol_whitelist=none,format_whitelist=%{}%{formats}",
            formats.len()
        );
        for (name, value) in [
            ("config", "no"),
            ("load-scripts", "no"),
            ("autoload-files", "no"),
            ("access-references", "no"),
            ("ordered-chapters", "no"),
            ("ytdl", "no"),
            ("load-auto-profiles", "no"),
            ("load-commands", "no"),
            ("load-console", "no"),
            ("load-context-menu", "no"),
            ("load-positioning", "no"),
            ("load-select", "no"),
            ("load-stats-overlay", "no"),
            ("osc", "no"),
            ("sub-auto", "no"),
            ("audio-file-auto", "no"),
            ("cover-art-auto", "no"),
            ("sid", "no"),
            ("demuxer", "+lavf"),
            ("demuxer-lavf-o", &lavf),
            ("demuxer-max-bytes", "8MiB"),
            ("demuxer-max-back-bytes", "2MiB"),
            ("vo", "libmpv"),
            // The SW render API needs CPU-readable frames, even with GPU decoding.
            ("hwdec", decoder.option()),
            ("vd-lavc-threads", &workers.to_string()),
            ("ad-lavc-threads", "1"),
            ("zimg-threads", "1"),
            ("zimg-dither", "no"),
            ("background", "color"),
            ("background-color", "#000000"),
            ("image-display-duration", "inf"),
            ("keep-open", "yes"),
            ("osd-level", "0"),
            ("audio-display", "no"),
        ] {
            client.option(name, value)?;
        }
        if null_audio {
            client.option("ao", "null")?;
        }
        unsafe {
            check(mpv_initialize(handle))?;
            for (id, name) in [(1, c"pause"), (2, c"eof-reached")] {
                check(mpv_observe_property(
                    handle,
                    id,
                    name.as_ptr(),
                    mpv_format_MPV_FORMAT_FLAG,
                ))?;
            }
        }
        Ok(client)
    }

    fn option(&self, name: &str, value: &str) -> Result<()> {
        let key = CString::new(name).unwrap();
        let data = CString::new(value).unwrap();
        check(unsafe { mpv_set_option_string(self.0, key.as_ptr(), data.as_ptr()) })
            .map_err(|error| format!("{name}: {error}"))
    }

    fn command(&self, args: &[&str]) -> Result<()> {
        let strings = args
            .iter()
            .map(|s| CString::new(*s))
            .collect::<std::result::Result<Vec<_>, _>>()
            .map_err(|e| e.to_string())?;
        let mut pointers: Vec<_> = strings.iter().map(|s| s.as_ptr()).collect();
        pointers.push(ptr::null());
        check(unsafe { mpv_command(self.0, pointers.as_mut_ptr()) })
    }
}

struct Renderer(*mut mpv_render_context);
// SAFETY: transferred exactly once, then accessed and freed only on its worker.
// The client outlives that worker. No OpenGL context is involved.
unsafe impl Send for Renderer {}

impl Drop for Renderer {
    fn drop(&mut self) {
        unsafe { mpv_render_context_free(self.0) }
    }
}

fn param(type_: mpv_render_param_type, data: *mut c_void) -> mpv_render_param {
    mpv_render_param { type_, data }
}

impl Renderer {
    fn new(client: &Client) -> Result<Self> {
        let mut context = ptr::null_mut();
        let mut params = [
            param(
                mpv_render_param_type_MPV_RENDER_PARAM_API_TYPE,
                c"sw".as_ptr().cast_mut().cast(),
            ),
            param(0, ptr::null_mut()),
        ];
        check(unsafe { mpv_render_context_create(&mut context, client.0, params.as_mut_ptr()) })?;
        Ok(Self(context))
    }

    fn render(&self, frame: &mut Frame) -> Result<()> {
        let mut dimensions = [frame.width() as i32, frame.height() as i32];
        let mut params = [
            param(
                mpv_render_param_type_MPV_RENDER_PARAM_SW_SIZE,
                dimensions.as_mut_ptr().cast(),
            ),
            param(
                mpv_render_param_type_MPV_RENDER_PARAM_SW_FORMAT,
                c"rgb0".as_ptr().cast_mut().cast(),
            ),
            param(
                mpv_render_param_type_MPV_RENDER_PARAM_SW_STRIDE,
                ptr::from_mut(&mut frame.stride).cast(),
            ),
            param(
                mpv_render_param_type_MPV_RENDER_PARAM_SW_POINTER,
                frame.storage[frame.offset..].as_mut_ptr().cast(),
            ),
            param(0, ptr::null_mut()),
        ];
        // All pointers live through this call. The aligned allocation includes
        // the last row's padding. Default libmpv target-time waiting is enabled.
        check(unsafe { mpv_render_context_render(self.0, params.as_mut_ptr()) })
    }

    fn run(self, shared: Arc<Mutex<Output>>) {
        // Drop the renderer before the callback context, even on unwind.
        let current = thread::current();
        self.run_with_callback(&current, shared);
    }

    fn run_with_callback(self, current: &Thread, shared: Arc<Mutex<Output>>) {
        unsafe extern "C" fn wake(data: *mut c_void) {
            // The handle stays alive until after callback removal and context release.
            unsafe { &*data.cast::<Thread>() }.unpark();
        }
        unsafe {
            mpv_render_context_set_update_callback(
                self.0,
                Some(wake),
                ptr::from_ref(current).cast_mut().cast(),
            )
        };
        let mut previous = None;
        loop {
            thread::park();
            let update = unsafe { mpv_render_context_update(self.0) } & 1 != 0;
            let (size, revision) = {
                let mut output = shared.lock().unwrap();
                if output.stop {
                    break;
                }
                if !std::mem::take(&mut output.redraw) && !update {
                    continue;
                }
                (output.size, output.revision)
            };
            let mut frame = previous
                .take()
                .filter(|f: &Frame| f.size == size)
                .unwrap_or_else(|| Frame::new(size));
            let start = Instant::now();
            let result = self.render(&mut frame);
            let mut output = shared.lock().unwrap();
            output.stats.render_us += start.elapsed().as_micros() as u64;
            output.stats.updates += u64::from(update);
            if let Err(error) = result {
                output.error = Some(error);
                break;
            }
            if output.active && output.revision == revision {
                previous = output.frame.replace(frame);
                output.stats.replaced += u64::from(previous.is_some());
            }
        }
        unsafe { mpv_render_context_set_update_callback(self.0, None, ptr::null_mut()) };
        drop(self);
    }
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Stats {
    pub updates: u64,
    pub replaced: u64,
    pub render_us: u64,
}

struct Output {
    size: Size,
    revision: u64,
    active: bool,
    redraw: bool,
    stop: bool,
    frame: Option<Frame>,
    error: Option<String>,
    stats: Stats,
}

#[derive(Debug, PartialEq)]
pub enum Event {
    Playing,
    Paused(bool),
    Ended(bool),
}

pub struct Engine {
    client: Client,
    // fd:// borrows this descriptor through client teardown.
    _file: File,
    shared: Arc<Mutex<Output>>,
    worker: Option<JoinHandle<()>>,
    seeking: bool,
}

impl Drop for Engine {
    fn drop(&mut self) {
        let _ = self.client.command(&["stop"]);
        let worker = self.worker.take().unwrap();
        self.shared.lock().unwrap().stop = true;
        worker.thread().unpark();
        let _ = worker.join();
    }
}

impl Engine {
    pub fn open(
        path: &Path,
        size: Size,
        workers: u8,
        decoder: Decoder,
        null_audio: bool,
    ) -> Result<Self> {
        if !path.is_absolute() || !path.is_file() {
            return Err("expected an absolute local regular file".into());
        }
        let file = File::options()
            .read(true)
            .custom_flags(libc::O_NONBLOCK | libc::O_NOCTTY)
            .open(path)
            .map_err(|e| e.to_string())?;
        if !file.metadata().map_err(|e| e.to_string())?.is_file() {
            return Err("not a regular file".into());
        }
        let input = format!("fd://{}", file.as_raw_fd());
        let client = Client::new(workers, decoder, null_audio)?;
        let renderer = Renderer::new(&client)?;
        let shared = Arc::new(Mutex::new(Output {
            size,
            revision: 0,
            active: false,
            redraw: false,
            stop: false,
            frame: None,
            error: None,
            stats: Stats::default(),
        }));
        let output = shared.clone();
        let worker = thread::Builder::new()
            .name("render".into())
            .spawn(move || renderer.run(output))
            .map_err(|e| e.to_string())?;
        let engine = Self {
            client,
            _file: file,
            shared,
            worker: Some(worker),
            seeking: false,
        };
        engine.client.command(&["loadfile", &input])?;
        Ok(engine)
    }

    pub fn property(&self, key: &CStr) -> Option<String> {
        unsafe {
            let data = mpv_get_property_string(self.client.0, key.as_ptr());
            if data.is_null() {
                return None;
            }
            let value = CStr::from_ptr(data).to_string_lossy().into_owned();
            mpv_free(data.cast());
            Some(value)
        }
    }

    pub fn pause(&self, paused: bool) -> Result<()> {
        self.client
            .command(&["set", "pause", if paused { "yes" } else { "no" }])
    }

    pub fn seek(&mut self, seconds: f64) -> Result<()> {
        self.client
            .command(&["seek", &seconds.to_string(), "relative+exact"])?;
        self.seeking = true;
        let mut output = self.shared.lock().unwrap();
        output.active = false;
        output.frame = None;
        output.revision += 1;
        Ok(())
    }

    pub fn resize(&self, size: Size) {
        let mut output = self.shared.lock().unwrap();
        output.revision += 1;
        output.frame = None;
        output.size = size;
        output.redraw = true;
        self.worker.as_ref().unwrap().thread().unpark();
    }

    pub fn stats(&self) -> Stats {
        self.shared.lock().unwrap().stats
    }

    pub fn take_frame(&self) -> Option<Frame> {
        self.shared.lock().unwrap().frame.take()
    }

    #[allow(non_upper_case_globals)] // bindgen event constants
    pub fn poll(&mut self) -> Result<Option<Event>> {
        if let Some(error) = self.shared.lock().unwrap().error.take() {
            return Err(error);
        }
        loop {
            // libmpv owns the event and payload until our next wait_event.
            let event = unsafe { &*mpv_wait_event(self.client.0, 0.0) };
            match event.event_id {
                mpv_event_id_MPV_EVENT_NONE => return Ok(None),
                mpv_event_id_MPV_EVENT_FILE_LOADED => {
                    if self.property(c"vid").as_deref().is_none_or(|id| id == "no") {
                        return Err("input has no video or image track".into());
                    }
                }
                mpv_event_id_MPV_EVENT_SEEK => self.seeking = false,
                mpv_event_id_MPV_EVENT_PLAYBACK_RESTART if !self.seeking => {
                    let mut output = self.shared.lock().unwrap();
                    output.active = true;
                    output.redraw = true;
                    output.revision += 1;
                    self.worker.as_ref().unwrap().thread().unpark();
                    return Ok(Some(Event::Playing));
                }
                mpv_event_id_MPV_EVENT_PROPERTY_CHANGE => {
                    let property = unsafe { &*event.data.cast::<mpv_event_property>() };
                    if property.format == mpv_format_MPV_FORMAT_FLAG {
                        let flag = unsafe { *property.data.cast::<i32>() } != 0;
                        // EOF can precede the final timed presentation. Force a fresh
                        // snapshot at pause, even when the consumer held no credit.
                        if event.reply_userdata == 1 && flag {
                            let size = self.shared.lock().unwrap().size;
                            self.resize(size);
                        }
                        return Ok(Some(if event.reply_userdata == 1 {
                            Event::Paused(flag)
                        } else {
                            Event::Ended(flag)
                        }));
                    }
                }
                mpv_event_id_MPV_EVENT_END_FILE => {
                    let end = unsafe { &*event.data.cast::<mpv_event_end_file>() };
                    check(end.error)?;
                    return Err("media closed unexpectedly".into());
                }
                mpv_event_id_MPV_EVENT_SHUTDOWN | mpv_event_id_MPV_EVENT_QUEUE_OVERFLOW => {
                    return Err("libmpv stopped".into());
                }
                _ => {}
            }
        }
    }
}
