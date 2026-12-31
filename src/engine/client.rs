use super::{Decoder, Event, MAX_WORKERS, Result};
use libmpv2_sys::*;
use std::ffi::{CStr, CString};
use std::fs::File;
use std::os::fd::AsRawFd;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;
use std::ptr;

pub(super) fn check(code: i32) -> Result<()> {
    if code < 0 {
        // libmpv owns this static NUL-terminated description.
        return Err(unsafe { CStr::from_ptr(mpv_error_string(code)) }
            .to_string_lossy()
            .into_owned());
    }
    Ok(())
}

pub(super) struct Client {
    pub(super) handle: *mut mpv_handle,
    // fd:// borrows this descriptor through client teardown.
    file: File,
    seeking: bool,
}

impl Drop for Client {
    fn drop(&mut self) {
        // Engine joins the renderer before dropping the sole client.
        unsafe { mpv_terminate_destroy(self.handle) }
    }
}

impl Client {
    pub(super) fn new(
        path: &Path,
        workers: Option<u8>,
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
        if workers.is_some_and(|n| !(1..=MAX_WORKERS).contains(&n)) {
            return Err("invalid decoder worker count".into());
        }
        let handle = unsafe { mpv_create() };
        if handle.is_null() {
            return Err("mpv_create failed".into());
        }
        let client = Client {
            handle,
            file,
            seeking: false,
        };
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
            // Zero delegates the thread count to the video decoder.
            ("vd-lavc-threads", &workers.unwrap_or(0).to_string()),
            ("ad-lavc-threads", "1"),
            // Limit the player's software gain. Leave the output device untouched.
            ("volume", "100"),
            ("volume-max", "100"),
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
        check(unsafe { mpv_set_option_string(self.handle, key.as_ptr(), data.as_ptr()) })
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
        check(unsafe { mpv_command(self.handle, pointers.as_mut_ptr()) })
    }

    pub(super) fn load(&self) -> Result<()> {
        self.command(&["loadfile", &format!("fd://{}", self.file.as_raw_fd())])
    }

    pub(super) fn stop(&self) {
        let _ = self.command(&["stop"]);
    }

    pub(super) fn property(&self, key: &CStr) -> Option<String> {
        unsafe {
            let data = mpv_get_property_string(self.handle, key.as_ptr());
            if data.is_null() {
                return None;
            }
            let value = CStr::from_ptr(data).to_string_lossy().into_owned();
            mpv_free(data.cast());
            Some(value)
        }
    }

    pub(super) fn pause(&self, paused: bool) -> Result<()> {
        self.command(&["set", "pause", if paused { "yes" } else { "no" }])
    }

    pub(super) fn adjust_volume(&self, delta: i8) -> Result<()> {
        self.command(&["add", "volume", &delta.to_string()])
    }

    pub(super) fn loop_file(&self, enabled: bool) -> Result<()> {
        self.command(&["set", "loop-file", if enabled { "inf" } else { "no" }])
    }

    pub(super) fn seek(&mut self, seconds: f64, mode: &str) -> Result<()> {
        self.command(&["seek", &seconds.to_string(), mode])?;
        self.seeking = true;
        Ok(())
    }

    #[allow(non_upper_case_globals)] // bindgen event constants
    pub(super) fn poll(&mut self) -> Result<Option<Event>> {
        loop {
            // libmpv owns the event and payload until our next wait_event.
            let event = unsafe { &*mpv_wait_event(self.handle, 0.0) };
            match event.event_id {
                mpv_event_id_MPV_EVENT_NONE => return Ok(None),
                mpv_event_id_MPV_EVENT_FILE_LOADED => {
                    if self.property(c"vid").as_deref().is_none_or(|id| id == "no") {
                        return Err("input has no video or image track".into());
                    }
                }
                mpv_event_id_MPV_EVENT_SEEK => self.seeking = false,
                mpv_event_id_MPV_EVENT_PLAYBACK_RESTART if !self.seeking => {
                    return Ok(Some(Event::Playing));
                }
                mpv_event_id_MPV_EVENT_PROPERTY_CHANGE => {
                    let property = unsafe { &*event.data.cast::<mpv_event_property>() };
                    if property.format == mpv_format_MPV_FORMAT_FLAG {
                        let flag = unsafe { *property.data.cast::<i32>() } != 0;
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
