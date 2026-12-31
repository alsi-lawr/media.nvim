# media-nvim protocol v1

Start one helper per file, with stdin/stdout pipes. Use UTF-8. Each input
line is a JSON object with `v: 1` and `op`, terminated by LF. A line may
contain up to 16,384 bytes before LF. Wait for ready after open. Stop is
valid at any time. A malformed command exits with an error.

| op | Extra fields | Meaning |
|---|---|---|
| open | path, cols, rows, optional workers, fps, cells, hwdec, graphics | Absolute local regular file and requested viewport. Initial generation 1. |
| pause | | Toggle playback. Restart if the video has ended. |
| seek | seconds, generation | Nonzero signed 32-bit relative offset. Rapid requests accumulate while a seek is in progress. |
| seekto | fraction, generation | Seek to a fraction of the duration from 0 to 1. |
| volume | direction | Change player volume by 5 percentage points. Use -1 for down or 1 for up. |
| loop | enabled | Set repeat for the current video. Use a boolean. |
| resize | cols, rows, generation, optional graphics | Fit to a new viewport, including when paused. |
| step | direction, generation | Move 1% of the duration. Use -1 for back and 1 for forward. |
| credit | generation, seq | Retire exactly one matching frame after submission or discard. |
| stop | | Stop audio and exit. Stdin EOF and a closed output pipe also stop playback. |

Dimensions and limits are positive 32-bit integers. The helper defaults
to 1 video decoder worker, 30 presentations per second and 1,920 cells.
The limits are 4 workers, 30 presentations per second and 65,536 cells.
The plugin requests the full cell limit by default. The viewport also has
limits of 4,096 columns and 2,048 rows. Increase generation on every step,
seek, seekto or resize. Older or equal generations for these commands
are ignored. Sequence numbers increase across generations, starting at 1.

Stdout records end with LF. Each record can use up to 8 MiB including LF.
Accumulate fragments and split coalesced lines. JSON records include
`v: 1` and one of the following events.

| event | Fields |
|---|---|
| ready | generation, cols, rows, workers, fps, cells, hwdec_requested, hwdec, renderer, still, audio, duration, graphics, sixel_scale, looping, timeline, volume |
| state | generation, cols, rows, paused, ended, seeking, hwdec, position, looping, volume |
| end | generation. Media ended and remains open for seeking. |
| error | message. A partial frame or broken pipe may instead end with a nonzero exit and stderr diagnostic. |

When `ready.volume` is true, the helper accepts volume changes for videos.
The `state.volume` level ranges from 0 to 100 and starts at 100.

The ready flags `looping` and `timeline` indicate support for `loop` and `seekto`.
In state events, `looping` is a boolean. Playback starts with repeat off. The helper
reports position about four times a second during playback with a known duration.

Duration and position use seconds. A null value indicates an unknown
time. A step uses one second if the duration is unknown.
The helper keeps fractional targets for paused and queued steps. It
clamps each target to the video limits before the next step. Still
images ignore steps. The explicit `seek` command still accepts seconds.

The optional `open.hwdec` boolean defaults to false. Omit the field when
disabled for compatibility with older v1 helpers. A true request selects
`auto-copy` so a hardware decoder can deliver frames to the software
renderer. `ready.hwdec_requested` reports `no` or `auto-copy`. The separate
`hwdec` field samples libmpv's `hwdec-current`. A null value means unknown,
`no` means software, and a backend name identifies the selected decoder.
The helper refreshes this reading in state events about once per second
while video plays, including when credit is withheld.

When `ready.graphics` is true, a resize can select a native renderer.
For example, send `"graphics":{"kind":"kitty","id":47,"width":640,"height":360}`.
Use `kitty` or `sixel` with a positive 32-bit image ID and pixel dimensions.
The helper caps the source width at 640 and height at 384. When `ready.sixel_scale`
is true, set `display_width` and `display_height` in `graphics` to scale the SIXEL
output up to 4096 × 2304 pixels. Omit `graphics` to select cells.
The `ready.renderer` field describes libmpv's rendering API.

Frame lines are `F <generation> <seq>\t<drawing>\n` with literal spaces,
tab and LF. Send cell drawings to the virtual terminal. Position native drawings
at the viewer origin and send them to the host terminal. Discard a
superseded generation but still acknowledge the exact pair once. Duplicate
or mismatched credits have no effect. The helper waits for credit before
converting the latest surface. It continues processing controls and libmpv
events while waiting. Acknowledgement measures submission only.

The helper opens the file itself and passes a borrowed descriptor to
libmpv. It uses only the libavformat demuxer with a format allowlist,
disables nested protocol opens and turns off external file discovery,
configuration and scripts. Support for video and still codecs depends on
the installed system library.

## Scripted check

Use the [engine fixture setup](engine.md). Run the following with Linux
and Python 3 from the repository root.

```sh
cargo build --release --locked
python3 tests/bridge.py "${CARGO_TARGET_DIR:-target}/release/media-nvim" "$MEDIA_FIXTURES"
```

The test creates two playlists inside the fixture directory, sets
`MEDIA_NVIM_NULL_AUDIO` for timed silent output and sets `MEDIA_NVIM_STATS`
to emit one JSON diagnostics line on stderr at shutdown. Rendering time
includes target-time waits. Updates count libmpv render requests, which
can include repaints. Replacements count previously unconsumed surfaces.
