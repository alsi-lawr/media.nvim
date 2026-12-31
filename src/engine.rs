mod client;
mod render;

use client::Client;
use render::Worker;
pub use render::{Frame, Size, Stats};
use std::path::Path;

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

#[derive(Debug, PartialEq)]
pub enum Event {
    Playing,
    Paused(bool),
    Ended(bool),
}

pub struct Engine {
    // Fields drop in declaration order. Join the renderer before destroying mpv.
    render: Worker,
    client: Client,
}

impl Drop for Engine {
    fn drop(&mut self) {
        self.client.stop();
    }
}

impl Engine {
    pub fn open(
        path: &Path,
        size: Size,
        workers: impl Into<Option<u8>>,
        decoder: Decoder,
        null_audio: bool,
    ) -> Result<Self> {
        let client = Client::new(path, workers.into(), decoder, null_audio)?;
        let render = Worker::start(&client, size)?;
        let engine = Self { render, client };
        engine.client.load()?;
        Ok(engine)
    }

    pub fn pause(&self, paused: bool) -> Result<()> {
        self.client.pause(paused)
    }

    pub fn adjust_volume(&self, delta: i8) -> Result<u8> {
        self.client.adjust_volume(delta)?;
        self.property(c"volume")
            .and_then(|s| s.parse::<f64>().ok())
            .map(|level| level.round() as u8)
            .ok_or_else(|| "volume unavailable".into())
    }

    pub fn loop_file(&self, enabled: bool) -> Result<()> {
        self.client.loop_file(enabled)
    }

    pub fn seek(&mut self, seconds: f64) -> Result<()> {
        self.client.seek(seconds, "relative+exact")?;
        self.render.invalidate();
        Ok(())
    }

    pub fn seek_to(&mut self, seconds: f64) -> Result<()> {
        self.client.seek(seconds, "absolute+exact")?;
        self.render.invalidate();
        Ok(())
    }

    pub fn resize(&self, size: Size) {
        self.render.redraw(Some(size));
    }

    pub fn stats(&self) -> Stats {
        self.render.stats()
    }

    pub fn take_frame(&self) -> Option<Frame> {
        self.render.take_frame()
    }

    pub fn poll(&mut self) -> Result<Option<Event>> {
        self.render.check()?;
        let event = self.client.poll()?;
        match event {
            Some(Event::Playing) => self.render.restart(),
            // EOF can precede the final timed presentation.
            Some(Event::Paused(true)) => self.render.redraw(None),
            _ => {}
        }
        Ok(event)
    }

    pub fn is_still(&self) -> bool {
        self.client
            .property(c"current-tracks/video/image")
            .as_deref()
            == Some("yes")
    }

    pub fn active_decoder(&self) -> Option<String> {
        self.client.property(c"hwdec-current")
    }

    pub fn audio_output(&self) -> Option<String> {
        self.client.property(c"current-ao")
    }

    pub fn workers(&self) -> WorkerCounts {
        WorkerCounts {
            video: self.client.property(c"vd-lavc-threads"),
            audio: self.client.property(c"ad-lavc-threads"),
            scaler: self.client.property(c"zimg-threads"),
        }
    }

    pub fn property(&self, key: &std::ffi::CStr) -> Option<String> {
        self.client.property(key)
    }
}

pub struct WorkerCounts {
    pub video: Option<String>,
    pub audio: Option<String>,
    pub scaler: Option<String>,
}
