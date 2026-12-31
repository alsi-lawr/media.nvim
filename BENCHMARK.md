# Playback measurements

See [the 4K terminal comparison](MATRIX.md) for measurements across 12
terminals, timed replays and separate GPU rendering and decoding tests.

On 31 December 2026, both terminals showed **29.8–30.0 visible updates/s**
at the default 30 fps limit. The last visible change after pressing Space
occurred within 74 ms. Across the default runs, the image trailed the
captured audio by 15–64 ms. These observations met the proposed 15 updates/s,
200 ms pause and 100 ms sync goals for this fixture and viewport.

The host was a Ryzen 9 9950X3D with 32 logical CPUs running Linux on NixOS.
One release binary used libmpv 0.42.0 (client API 2.6), one worker each for
video decoding, audio decoding and zimg, software decoding and the software
render context. Neovim 0.13.0 ran in Alacritty 0.17.0 and Kitty 0.51.1
without a multiplexer. Both terminals used true colour on isolated Xvfb
displays. Cells measured 9×18 pixels. The 80×26 editor held an 80×24
viewer, or 720×432 pixels showing 80×48 samples.

## Results

Each row represents one run. The steady interval began one second after
opening the video and lasted 4.598–4.602 seconds. CPU seconds and memory
cover the shared scope. Memory shows the warm value at the start of the
interval and the peak observed by the kernel through playback. Submitted
counts calls to Neovim's virtual terminal per second. Visible counts
distinct frame IDs sampled on screen per second. The rates can differ by
one frame at interval boundaries. Skipped counts missing IDs between the
first and last visible frames of that interval.

| Terminal | CPU quota | fps cap | CPU s | MiB warm / peak | Submitted/s | Visible/s | Skipped |
|---|---:|---:|---:|---:|---:|---:|---:|
| Alacritty | uncapped | 30 | 1.176 | 78.3 / 80.3 | 29.8 | 30.0 | 0 |
| Kitty | uncapped | 30 | 1.318 | 118.0 / 123.1 | 29.8 | 29.8 | 0 |
| Alacritty | 100% | 30 | 1.175 | 80.1 / 81.2 | 29.8 | 30.0 | 0 |
| Kitty | 100% | 30 | 1.292 | 117.8 / 122.8 | 29.8 | 30.0 | 0 |
| Alacritty | 50% | 30 | 1.168 | 77.3 / 80.5 | 29.8 | 30.0 | 0 |
| Kitty | 50% | 30 | 1.269 | 117.5 / 123.2 | 29.8 | 30.0 | 0 |
| Alacritty | 50% | 15 | 0.645 | 78.5 / 79.9 | 14.8 | 15.0 | 68 |
| Kitty | 50% | 15 | 0.760 | 117.2 / 123.0 | 14.8 | 15.0 | 68 |

Times below are milliseconds. First measures video open to the first
visible ID, after showing a JPEG. Pause measures key injection to both the
helper's state response and the last observed frame change. Seek shows the
delay until the new frame appeared after each arrow. Close measures q to
helper exit. Sync gives the median and maximum image lag across nine pulses
per run, including startup and three pulses after seeking.

| Terminal | Quota | fps cap | First | Pause response / settled | Seek ← / → | Close | Sync median / max |
|---|---:|---:|---:|---:|---:|---:|---:|
| Alacritty | uncapped | 30 | 88 | 2 / 69 | 81 / 74 | 26 | 31 / 61 |
| Kitty | uncapped | 30 | 93 | 4 / 74 | 80 / 26 | 28 | 27 / 55 |
| Alacritty | 100% | 30 | 85 | 2 / 68 | 25 / 26 | 28 | 27 / 50 |
| Kitty | 100% | 30 | 87 | 4 / 74 | 80 / 25 | 29 | 30 / 51 |
| Alacritty | 50% | 30 | 85 | 2 / 68 | 26 / 26 | 30 | 27 / 59 |
| Kitty | 50% | 30 | 90 | 4 / 74 | 81 / 81 | 29 | 28 / 64 |
| Alacritty | 50% | 15 | 87 | 2 / 68 | 26 / 75 | 28 | 65 / 77 |
| Kitty | 50% | 15 | 88 | 4 / 74 | 81 / 26 | 29 | 65 / 74 |

The 15 fps setting saved 45% of steady CPU time in Alacritty and 40% in
Kitty under the half-CPU quota. Short events were easier to miss. At 30
fps, each run missed the first one-frame flash and displayed the other
eight. At 15 fps, each run missed all nine one-frame flashes. Both rates
showed all nine longer flashes starting at the same source timestamps.

## What was measured

- The generated 12-second FFV1/PCM clip has 360 frames at 640×360 and
  30 fps. Each frame encodes a nine-bit ID in a black and white strip.
  Two patches flash for one and four frames respectively at each whole
  second. A 40 ms tone starts at the same instant.
- The observer read X11 root-window pixels roughly every 6 ms. A private
  PulseAudio null sink received the helper's normal PulseAudio output.
  The observer read its monitor in 5 ms blocks at 48 kHz. Both paths used
  one monotonic clock. Pulse timestamps account for the remaining samples
  in the block. Sampling, capture buffering and process scheduling add
  uncertainty. These measurements cover the displayed X11 buffer and
  captured audio signal. Physical panel latency, speaker latency and a
  human listening check remain unmeasured.
- The runner verified that the terminal, editor and helper PIDs belonged
  to the same transient systemd user scope. The scope had no CPU cap for
  baseline, then cgroup v2 `cpu.max` values of `100000 100000` and
  `50000 100000`. These permit one and half a logical CPU worth of time
  per period, spread across cores. The kernel recorded throttling at
  startup in the capped runs. Throttling counts stayed flat during the
  steady interval. Xvfb, the audio server and observer ran outside the
  scope. No machine-wide settings changed.
- Both terminals had llvmpipe worker threads in every run. Alacritty
  also reported llvmpipe, LLVM 23.1.7, Mesa 26.3.3. All runs set
  `LP_NUM_THREADS=2`. Capped runs additionally forced software GL.
  Neovim used its terminal UI. The helper reported `hwdec=no` and
  `renderer=sw`. Hardware-accelerated terminal drawing was unavailable.
- The complete playback sequence produced 261 libmpv render updates per
  run, including repaints. At 30 fps, the helper produced 257 drawings,
  replacing one or two unconsumed surfaces. At 15 fps, it produced 133
  drawings and replaced 125 surfaces. Conversion took 14.9–16.2 ms
  total at 30 fps and 8.1–8.6 ms at 15 fps. Rendering took about 8.46 s
  including waits for presentation time. Neovim's channel calls averaged
  126–141 µs. Decoder-only time and isolated terminal redraw time were
  unavailable. The visible ID measurements include the full pipeline.
- Earlier trials exposed stale scrollback after resizing and about 27
  submissions/s from fixed polling. The viewer now uses the virtual
  terminal's alternate screen. The helper waits for the exact presentation
  deadline. Reported runs include both fixes. The viewer showed the JPEG
  with red above blue, sought to IDs 18 and 168 while paused, repainted at
  64×20 and 80×24, resumed, and closed cleanly.
- Twenty headless open/close cycles left no viewer buffers, windows,
  terminal channels, active jobs or viewer autocommands. A corrupt file
  and a temporary helper with a deliberately missing libmpv dependency
  each produced one error. The bridge tests also held credit, constrained
  the output pipe to 4 KiB and tested duplicate acknowledgements and EOF.
  Only one drawing may await credit and one latest surface may wait for
  conversion.

The software matrix above used 80×24 cells at 30 fps or less. There was no
test on a physical low-end machine. CPU time quotas do not simulate slower
cores, different memory bandwidth or a different display stack.

## Optional hardware decoding

A separate test on the same host used a 12-second moving landscape
(3840×2160, 30 fps, 8-bit H.264 4:2:0, silent). Alacritty ran at 3840×2160
on Xvfb with llvmpipe and two GL workers. Neovim displayed 120×34 cells
with a 4096-cell budget, one decoder worker and a 30 fps limit. Each run
opened the same video after a JPEG, paused at 4.15 seconds, resumed 920 ms
later and closed at 10.2 seconds. With [hardware decoding](README.md#optional-hardware-video-decoding)
enabled, libmpv reported `nvdec-copy` throughout playback on a GeForce
RTX 5080 (driver 621.73.07). Software runs reported `no`. The renderer
remained `sw` in every run.

| CPU quota | Active decoder | Helper CPU s | Scope CPU s | Scope MiB | Submitted/s | Screen changes/s |
|---|---|---:|---:|---:|---:|---:|
| uncapped | software | 1.09 | 6.518 | 218.1 | 30.0 | 26.0 |
| uncapped | nvdec-copy | 0.45 | 5.910 | 280.1 | 29.7 | 25.7 |
| 50% | software | 0.59 | 1.502 | 227.8 | 8.7 | 4.0 |
| 50% | nvdec-copy | 0.43 | 1.504 | 289.2 | 18.7 | 4.7 |

Each row covers seconds 1–4 after pressing Enter. Helper CPU time includes
user and system time from `/proc`. Scope totals include Alacritty, Neovim
and the helper, with membership and `cpu.max` verified as above. Memory
is the scope's `memory.current` at the end of the interval. Xvfb and the
screen recorder ran outside the scope. Submitted counts virtual terminal
writes. For screen changes, a 30 fps X11 capture sampled the viewer area
at 120×68. A change counted when more than 20 samples differed by over
16 luma levels on an 8-bit scale. This estimate can miss subtle motion
and updates between captures. It uses a different method from the frame
IDs in the smaller test.

Uncapped, hardware decoding saved 59% of helper CPU time and 9% across
the scope, with similar visible motion and about 62 MiB more scope memory.
Under the half-CPU quota, submissions more than doubled but the screen
still changed fewer than five times per second. Copying frames back and
drawing the terminal still cost CPU time. These single runs measure one
GPU and clip. The FFV1 fixture fell back to software with the option on,
as did the H.264 clip when hardware drivers were hidden from the helper.

## Reproduce

Use the [release build](README.md) and run from the checkout. The Linux
benchmark additionally needs Bash, Python 3, FFmpeg with libx264,
Xvfb, libX11, xdotool, Alacritty, Kitty, Mesa llvmpipe, PulseAudio
(`pulseaudio`, `parec`) and a systemd user session with cgroup v2 CPU and
memory control. Use a short, writable path for a fresh output directory.
Each pass creates its own private audio socket and display.

```sh
export MEDIA_FIXTURES="$PWD/target/fixtures"
export MEDIA_HELPER="$PWD/target/release/media-nvim"
tests/fixtures.sh "$MEDIA_FIXTURES"
tests/bench/fixture.sh "$MEDIA_FIXTURES"
unset MEDIA_NVIM_NULL_AUDIO
for terminal in alacritty kitty; do
  for quota in baseline 100 50; do
    python3 tests/bench/run.py "$terminal" "$quota" 30 "target/$terminal-$quota"
  done
  python3 tests/bench/run.py "$terminal" 50 15 "target/$terminal-low"
done
python3 tests/bench/report.py target/alacritty-* target/kitty-*
MEDIA_NVIM_NULL_AUDIO=1 nvim --headless -u NONE -i NONE -l tests/bench/lifecycle.lua
```

On NixOS, if the dynamic loader needs an explicit X11 path, set
`MEDIA_X11` to the absolute path of `libX11.so.6`. The runner saves
`result.json` with the sampled IDs, timestamps, PID and cgroup evidence,
and diagnostics. The report checks for a complete run. If an assertion
fails, inspect the run's process and viewer logs before using the numbers.
