use super::{
    Result,
    client::{Client, check},
};
use libmpv2_sys::*;
use std::ffi::c_void;
use std::ptr;
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle, Thread};
use std::time::Instant;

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
        check(unsafe {
            mpv_render_context_create(&mut context, client.handle, params.as_mut_ptr())
        })?;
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

pub(super) struct Worker {
    shared: Arc<Mutex<Output>>,
    thread: Option<JoinHandle<()>>,
}

impl Drop for Worker {
    fn drop(&mut self) {
        let thread = self.thread.take().unwrap();
        self.shared.lock().unwrap().stop = true;
        thread.thread().unpark();
        let _ = thread.join();
    }
}

impl Worker {
    pub(super) fn start(client: &Client, size: Size) -> Result<Self> {
        let renderer = Renderer::new(client)?;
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

        Ok(Self {
            shared,
            thread: Some(worker),
        })
    }

    pub(super) fn invalidate(&self) {
        let mut output = self.shared.lock().unwrap();
        output.active = false;
        output.frame = None;
        output.revision += 1;
    }

    pub(super) fn restart(&self) {
        let mut output = self.shared.lock().unwrap();
        output.active = true;
        output.redraw = true;
        output.revision += 1;
        self.thread.as_ref().unwrap().thread().unpark();
    }

    pub(super) fn redraw(&self, size: Option<Size>) {
        let mut output = self.shared.lock().unwrap();
        output.revision += 1;
        output.frame = None;
        if let Some(size) = size {
            output.size = size;
        }
        output.redraw = true;
        self.thread.as_ref().unwrap().thread().unpark();
    }

    pub(super) fn check(&self) -> Result<()> {
        self.shared.lock().unwrap().error.take().map_or(Ok(()), Err)
    }

    pub(super) fn stats(&self) -> Stats {
        self.shared.lock().unwrap().stats
    }

    pub(super) fn take_frame(&self) -> Option<Frame> {
        self.shared.lock().unwrap().frame.take()
    }
}
