use crate::Result;
use crate::graphics::Graphics;
use media_nvim::cells::{DEFAULT_CELLS, MAX_CELLS, Surface, Viewport};
use media_nvim::engine::{DEFAULT_WORKERS, Decoder, Engine, Event, MAX_WORKERS, Size};
use serde::Deserialize;
use serde_json::json;
use std::path::PathBuf;
use std::time::{Duration, Instant};

const DEFAULT_FPS: u32 = 30;
const MAX_FPS: u32 = 30;
const MAX_RECORD: usize = 2_097_152;

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub(super) enum Command {
    Open {
        path: PathBuf,
        cols: u32,
        rows: u32,
        workers: Option<u32>,
        #[serde(default)]
        hwdec: bool,
        fps: Option<u32>,
        cells: Option<u32>,
        graphics: Option<Graphics>,
    },
    Pause,
    Loop {
        enabled: bool,
    },
    Resize {
        cols: u32,
        rows: u32,
        graphics: Option<Graphics>,
        generation: u64,
    },
    Seek {
        seconds: i32,
        generation: u64,
    },
    SeekTo {
        fraction: f64,
        generation: u64,
    },
    Step {
        direction: i8,
        generation: u64,
    },
    Zoom {
        direction: i8,
        generation: u64,
    },
    Credit {
        generation: u64,
        seq: u64,
    },
    Stop,
}

fn size(view: Viewport, graphics: Option<Graphics>) -> Result<Size> {
    match graphics {
        Some(graphics) => graphics.size(),
        None => Size::new(view.columns(), view.rows() * 2),
    }
}

#[derive(PartialEq)]
enum Credit {
    Free,
    Writing(u64, u64),
    Waiting(u64, u64),
}

#[derive(PartialEq)]
enum Startup {
    Loading,
    Announce,
    Ready,
}

pub(super) struct Session {
    engine: Engine,
    view: Viewport,
    graphics: Option<Graphics>,
    zoom_log2: f64,
    cells: usize,
    fps: u32,
    workers: u8,
    decoder: Decoder,
    active_decoder: Option<String>,
    next_decoder_check: Instant,
    next_position_check: Instant,
    startup: Startup,
    paused: bool,
    looping: bool,
    still: bool,
    ended: bool,
    state_pending: bool,
    end_pending: bool,
    seeking: bool,
    duration: Option<f64>,
    target: Option<f64>,
    queued_seek: bool,
    generation: u64,
    seq: u64,
    credit: Credit,
    next: Instant,
    conversion_us: u64,
    peak_bytes: usize,
}

fn step(duration: Option<f64>, direction: i8) -> f64 {
    duration.map_or(1.0, |value| value / 100.0) * f64::from(direction)
}

fn destination(start: f64, seconds: f64, duration: Option<f64>) -> f64 {
    (start + seconds).clamp(0.0, duration.unwrap_or(f64::MAX))
}

impl Session {
    pub(super) fn open(command: Command) -> Result<Self> {
        let Command::Open {
            path,
            cols,
            rows,
            workers,
            hwdec,
            fps,
            cells,
            graphics,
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
        let automatic = std::env::var("MEDIA_NVIM_BENCH_AUTO_THREADS").as_deref() == Ok("1");
        let cells = (cells.unwrap_or(DEFAULT_CELLS as u32) as usize).min(MAX_CELLS);
        let view = Viewport::fit(cols, rows, cells)?;
        let decoder = if hwdec {
            Decoder::AutoCopy
        } else {
            Decoder::Software
        };
        let engine = Engine::open(
            &path,
            size(view, graphics)?,
            (!automatic).then_some(workers),
            decoder,
            std::env::var_os("MEDIA_NVIM_NULL_AUDIO").is_some(),
        )?;
        Ok(Self {
            engine,
            view,
            graphics,
            zoom_log2: 0.0,
            cells,
            fps,
            workers: if automatic { 0 } else { workers },
            decoder,
            active_decoder: None,
            next_decoder_check: Instant::now(),
            next_position_check: Instant::now(),
            startup: Startup::Loading,
            paused: false,
            looping: false,
            still: false,
            ended: false,
            state_pending: false,
            end_pending: false,
            seeking: false,
            duration: None,
            target: None,
            queued_seek: false,
            generation: 1,
            seq: 0,
            credit: Credit::Free,
            next: Instant::now(),
            conversion_us: 0,
            peak_bytes: 0,
        })
    }

    fn position(&self) -> Option<f64> {
        self.engine.property(c"time-pos")?.parse().ok()
    }

    fn seek(&mut self, seconds: f64, generation: u64) -> Result<()> {
        // Preserve fractional steps when the paused frame timestamp is rounded.
        let start = self.target.or_else(|| self.position()).unwrap_or(0.0);
        self.seek_to(destination(start, seconds, self.duration), generation)
    }

    fn seek_to(&mut self, target: f64, generation: u64) -> Result<()> {
        self.generation = generation;
        self.state_pending = true;
        if self.still {
            return Ok(());
        }
        // Keep only the most recent target while a seek is in flight.
        self.target = Some(target);
        if self.seeking {
            self.queued_seek = true;
        } else {
            self.engine.seek_to(target)?;
            self.seeking = true;
        }
        Ok(())
    }

    pub(super) fn apply(&mut self, command: Command) -> Result<()> {
        if self.startup == Startup::Loading {
            return Err("wait for ready".into());
        }
        match command {
            Command::Credit { generation, seq } => {
                if self.credit == Credit::Waiting(generation, seq) {
                    self.credit = Credit::Free;
                }
            }
            Command::Pause => {
                self.paused = !self.paused;
                self.engine.pause(self.paused)?;
                self.state_pending = true;
            }
            Command::Loop { enabled } => {
                if !self.still {
                    self.engine.loop_file(enabled)?;
                    self.looping = enabled;
                    if enabled && self.ended {
                        self.end_pending = false;
                        self.seek_to(0.0, self.generation)?;
                        self.paused = false;
                        self.engine.pause(false)?;
                    }
                }
                self.state_pending = true;
            }
            Command::Resize {
                cols,
                rows,
                graphics,
                generation,
            } if generation > self.generation => {
                self.view = Viewport::fit(cols, rows, self.cells)?;
                self.graphics = graphics;
                // A new encoder needs a fresh frame even when paused at the same size.
                self.engine.resize(size(self.view, graphics)?);
                self.generation = generation;
                self.state_pending = true;
            }
            Command::Seek {
                seconds,
                generation,
            } if generation > self.generation => {
                if seconds == 0 {
                    return Err("zero seek".into());
                }
                self.seek(f64::from(seconds), generation)?;
            }
            Command::SeekTo {
                fraction,
                generation,
            } if generation > self.generation => {
                if !(0.0..=1.0).contains(&fraction) {
                    return Err("invalid seek fraction".into());
                }
                if let Some(duration) = self.duration {
                    self.seek_to(fraction * duration, generation)?;
                } else {
                    self.generation = generation;
                    self.state_pending = true;
                }
            }
            Command::Step {
                direction,
                generation,
            } if generation > self.generation => {
                if !matches!(direction, -1 | 1) {
                    return Err("invalid step direction".into());
                }
                self.seek(step(self.duration, direction), generation)?;
            }
            Command::Zoom {
                direction,
                generation,
            } if generation > self.generation => {
                if !matches!(direction, -1 | 1) {
                    return Err("invalid zoom direction".into());
                }
                // mpv scales about the center by 2^video-zoom, without resizing the surface.
                self.zoom_log2 = (self.zoom_log2 + f64::from(direction) / 4.0).clamp(-1.0, 2.0);
                self.engine.zoom(self.zoom_log2)?;
                self.generation = generation;
                self.state_pending = true;
            }
            Command::Seek { .. }
            | Command::SeekTo { .. }
            | Command::Step { .. }
            | Command::Zoom { .. }
            | Command::Resize { .. } => {}
            _ => return Err("unexpected operation".into()),
        }
        Ok(())
    }

    pub(super) fn events(&mut self) -> Result<()> {
        while let Some(event) = self.engine.poll()? {
            match event {
                Event::Playing => {
                    if self.startup == Startup::Loading {
                        self.still = self.engine.is_still();
                        self.duration = self
                            .engine
                            .property(c"duration")
                            .and_then(|s| s.parse::<f64>().ok())
                            .filter(|d| d.is_finite() && *d > 0.0);
                        self.startup = Startup::Announce;
                    }
                    // Serialize seek/restart pairs. No intermediate restart
                    // may paint the generation of a newer queued seek.
                    if std::mem::take(&mut self.queued_seek) {
                        self.engine
                            .seek_to(self.target.expect("queued seek target"))?;
                    } else {
                        self.seeking = false;
                        if !self.paused {
                            self.target = None;
                        }
                    }
                }
                Event::Paused(paused) => {
                    self.paused = paused;
                    if !paused && !self.seeking {
                        self.target = None;
                    }
                }
                Event::Ended(ended) => {
                    self.ended = ended;
                    self.end_pending = ended;
                }
            }
            self.state_pending = true;
        }
        Ok(())
    }

    pub(super) fn flushed(&mut self) {
        if let Credit::Writing(generation, seq) = self.credit {
            self.credit = Credit::Waiting(generation, seq);
        }
    }

    pub(super) fn wake_after(&self) -> Duration {
        // Rounding up to a polling tick undershoots the frame rate.
        if (self.still || self.paused) && !self.seeking {
            Duration::from_millis(50)
        } else if self.credit != Credit::Free {
            Duration::from_millis(20)
        } else if let Some(remaining) = self.next.checked_duration_since(Instant::now()) {
            remaining.min(Duration::from_millis(20))
        } else {
            Duration::from_millis(4)
        }
    }

    pub(super) fn next_record(&mut self) -> Result<Option<String>> {
        if self.startup == Startup::Loading {
            return Ok(None);
        }
        if self.startup == Startup::Announce {
            self.startup = Startup::Ready;
            self.active_decoder = self.engine.active_decoder();
            self.next_decoder_check = Instant::now() + Duration::from_secs(1);
            return Ok(Some(
                json!({
                    "v": 1, "event": "ready", "generation": self.generation,
                    "cols": self.view.columns(), "rows": self.view.rows(),
                    "workers": self.workers, "fps": self.fps, "cells": self.cells,
                    "hwdec_requested": self.decoder.option(),
                    "hwdec": self.active_decoder,
                    "duration": self.duration,
                    "graphics": true,
                    "zoom": true,
                    "timeline": true,
                    "looping": true,
                    "renderer": "sw", "still": self.still, "audio": self.engine.audio_output(),
                })
                .to_string(),
            ));
        }
        let now = Instant::now();
        let playing = !self.still && !self.paused && !self.ended;
        // A backend selected at startup can fall back during playback.
        if playing && now >= self.next_decoder_check {
            self.active_decoder = self.engine.active_decoder();
            self.next_decoder_check = now + Duration::from_secs(1);
            self.state_pending = true;
        }
        let tick = playing && self.duration.is_some() && now >= self.next_position_check;
        if std::mem::take(&mut self.state_pending) || tick {
            self.next_position_check = now + Duration::from_millis(250);
            return Ok(Some(
                json!({
                    "v": 1, "event": "state", "generation": self.generation,
                    "cols": self.view.columns(), "rows": self.view.rows(),
                    "position": self.position(),
                    "zoom": self.zoom_log2.exp2(),
                    "looping": self.looping,
                    "paused": self.paused, "ended": self.ended, "seeking": self.seeking,
                    "hwdec": self.active_decoder,
                })
                .to_string(),
            ));
        }
        if std::mem::take(&mut self.end_pending) {
            return Ok(Some(
                json!({"v": 1, "event": "end", "generation": self.generation}).to_string(),
            ));
        }
        self.next_frame()
    }

    fn next_frame(&mut self) -> Result<Option<String>> {
        if self.seeking || self.credit != Credit::Free || Instant::now() < self.next {
            return Ok(None);
        }
        let Some(frame) = self.engine.take_frame() else {
            return Ok(None);
        };
        let start = Instant::now();
        let surface = Surface {
            width: frame.width(),
            height: frame.height(),
            stride: frame.stride,
            rgb0: frame.rgb0(),
        };
        let drawing = match self.graphics {
            Some(graphics) => graphics.draw(surface, self.view),
            None => self.view.draw(surface)?,
        };
        self.conversion_us += start.elapsed().as_micros() as u64;
        self.seq += 1;
        let mut record = format!("F {} {}\t", self.generation, self.seq);
        // The pipe adds the final LF. Reserve its byte before copying large frames.
        if record.len() + drawing.len() + 1 > MAX_RECORD {
            return Err("frame exceeds record limit".into());
        }
        record.reserve_exact(drawing.len() + 1);
        record.push_str(&drawing);
        self.credit = Credit::Writing(self.generation, self.seq);
        self.next = start + Duration::from_secs_f64(1. / self.fps as f64);
        self.peak_bytes = self.peak_bytes.max(drawing.len());
        Ok(Some(record))
    }
}

impl Drop for Session {
    fn drop(&mut self) {
        if std::env::var_os("MEDIA_NVIM_STATS").is_some() {
            let stats = self.engine.stats();
            let workers = self.engine.workers();
            eprintln!(
                "{}",
                json!({
                    "updates": stats.updates, "replaced": stats.replaced,
                    "render_us": stats.render_us, "conversion_us": self.conversion_us,
                    "frames": self.seq, "peak_drawing_bytes": self.peak_bytes,
                    "video_workers": workers.video,
                    "audio_workers": workers.audio,
                    "scaler_workers": workers.scaler,
                })
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{destination, step};

    #[test]
    fn step_uses_duration_or_one_second() {
        assert_eq!(step(None, -1), -1.0);
        assert_eq!(step(Some(2.0), 1), 0.02);
        assert_eq!(step(Some(5400.0), -1), -54.0);
    }

    #[test]
    fn each_repeat_clamps_before_the_next_step() {
        let duration = Some(2.0);
        for (start, direction, expected) in [(0.0, -1, 0.02), (2.0, 1, 1.98)] {
            let edge = destination(start, step(duration, direction), duration);
            assert_eq!(
                destination(edge, step(duration, -direction), duration),
                expected
            );
        }
    }
}
