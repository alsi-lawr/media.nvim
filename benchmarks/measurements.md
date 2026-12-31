# Playback measurements

## Video sizes

The [terminal test](terminal-playback.md) uses eight seconds of video.
FFmpeg removes the audio. It makes each clip directly from the source.
Each H.264 clip contains 240 frames at 30 frames per second (FPS).

| Label | Width | Height |
|---|---:|---:|
| 4K | 3840 | 2160 |
| 2K (QHD) | 2560 | 1440 |
| 1080p | 1920 | 1080 |
| 720p | 1280 | 720 |

The Xvfb display stays at 3840×2160 pixels.
Foot runs in a nested Weston session.
The editor has 120 columns and 36 rows.
The observer uses stripes and a reference in the bottom right corner to check the 120×34 viewer.

## Playback profiles

| Profile | Report label | Video decoder request | Shared CPU quota |
|---|---|---|---|
| `SW` | Uncapped | Software | None |
| `Half` | ½ CPU | Software | 50% |
| `HW` | HW | libmpv `auto-copy` | None |

The helper records the active decoder as the video plays.
The report identifies each decoder problem.

- A switch to software
- Mixed results
- An unknown decoder

Each profile sets `MEDIA_NVIM_BENCH_AUTO_THREADS=1`.
The video decoder selects the thread count with `vd-lavc-threads=0`.
The helper reports zero in `ready.workers`.
The test checks this value at shutdown.
The normal viewer defaults to one video worker.
Audio and zimg use one worker each.

The profiles do not set CPU affinity or `LP_NUM_THREADS`.
The test records process affinity and checks the parent quotas.
If a cgroup has no `cpu.max` file, it has no local quota.
A parent cgroup can still impose a limit.

## CPU and GPU use

CPU % is 100 times CPU seconds divided by elapsed seconds.
One logical CPU at full use gives 100%.
Short intervals can cross quota periods.
A quota limits CPU time. It does not simulate a specific processor.

The systemd scope includes these processes.

- The terminal
- Neovim
- The helper
- Auxiliary processes

The observer records the display costs and its own CPU use separately.
The process counters use procfs ticks.
Their sum can differ from the scope total.

The terminal test uses Mesa software graphics.
An llvmpipe worker identifies software GL.
The value `unconfirmed` means that the observer found no such worker.

The observer reads NVIDIA NVML counters for device 0 every 250 ms.
GPU % is the mean for the same interval as CPU %.
The counters include other work on the device.
Decoder samples can cover less than 250 ms.
A zero can miss activity between samples.
A dash indicates an unavailable value.

## Visible frames

The observer reads one X11 scanline approximately every 6 ms.
It starts before the request to open the video.
A marker covers the top fifteenth of each frame.
The observer checks these items.

- All 20 bits of the marker
- The reference bits and the complementary bits
- A frame ID that the helper already sent to the viewer

The observer waits 2.5 seconds after the helper starts.
Then it measures a two-second interval.
The highest visible ID before this interval sets the baseline.
Only an ID above the previous maximum counts as an update.

| Field | Definition |
|---|---|
| First ms | Time from the open request to the first valid visible ID |
| FPS | Visible updates divided by the measured interval in seconds |
| p95 ms | The 95th percentile of the times between visible updates |
| `seconds` | Actual interval length |
| `sent` | Frame submissions |
| `updates` | Visible updates |

An exclamation mark indicates a measurement issue.
The observer records invalid samples, ID reversals and gaps longer than one frame.
The report omits FPS if any of these conditions apply.

- The observer has no baseline.
- At least half of the samples are invalid.
- The observer collects fewer than 30 samples per second.

Uneven delivery can put 61 updates in two seconds of 30 FPS video.
The report keeps the measured rate.
The scanline can miss brief frames.
The test excludes physical display latency.

## Retries

If a terminal fails, the test keeps its log and continues.
Contour can select `vt100` by default.
If Contour fails or supplies insufficient data, the test tries `TERM=xterm-256color`.
The report identifies this change.

A calibration timeout or insufficient screen data causes one more attempt.
The test allows six seconds for calibration and five seconds for warm-up.
The report uses the first valid attempt.
If neither attempt supplies enough data, the report omits FPS.
It shows the first attempt with a visible frame when possible.
Each row uses data from one attempt.

## Saved data

Each run stores these details in `summary.json`.

- Source information and system details
- Viewer dimensions, calibration positions and terminal GL
- Decoder state, utilization and sample intervals
- Process costs and display costs
- Median time between updates
- Measurement issues and previous attempts

The trial directories contain the original observations in `result.json`.
The [separate cost tests](render-cost.md) also save their measurements in this file.

## Audio offset

The [audio test](audio-sync.md) uses a 640×360 FFV1 video with PCM audio.
A strip contains the frame ID.
Each second, a tone starts with two flashes.
One flash lasts one frame. The other lasts four frames.

The observer uses one monotonic clock for Xvfb and the PulseAudio monitor.
The offset is the time of the first visible flash minus the time of the tone.
The result includes uncertainty from the sample interval and system load.
It excludes physical display and speaker latency.

The audio server runs outside the playback scope.
The audio test sets `LP_NUM_THREADS=2`.

| Quota | CPU time for the scope |
|---|---|
| `baseline` | No local limit |
| `100` | One logical CPU |
| `50` | Half of one logical CPU |

Each audio trial saves these items in `result.json`.

- Frame IDs and timestamps
- Process IDs and cgroup data
- Diagnostics

The report script checks that the trial is complete.
