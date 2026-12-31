# Terminal playback benchmark

Run from the checkout on x86-64 Linux with the [Nix shell](tests/terminals.md)
and a systemd user session that delegates the cgroup v2 CPU controller.
Supply a local SDR video with at least eight seconds of 3840×2160 footage.

```sh
nix develop -c python3 -B tests/bench/benchmark.py --input target/benchmark-input/face.mp4
```

The portrait workload uses Artem Podrez's [A woman looking at the camera](https://www.pexels.com/video/a-woman-looking-at-the-camera-7048987/)
under the [Pexels license](https://www.pexels.com/license/). Select the
3840×2160 download on that page and save it at the path above, or supply
another local clip. The repository contains no third-party footage.
FFmpeg takes the first eight seconds, strips audio and produces four
240-frame H.264 clips at 30 fps. Each size comes directly from the original.
A marker occupies the top fifteenth of the picture. Choose a shot with
space above the subject. The 2K table uses QHD (2560×1440).

The command builds the release helper and runs every terminal in
`media-term --list` serially. It publishes `target/benchmark-4k/report.md` and
`report-fixed.md` after each trial. The fixed-width version uses fenced
tables for Markdown readers that collapse wide tables. The runner keeps
each run's clips, events, logs, measurements,
`summary.json` and Markdown under a separate `run-*` directory.
A failed terminal leaves a row and diagnostic log. Later trials continue.
Contour can select vt100 by default. On failure or insufficient screen data,
a second run uses `TERM=xterm-256color`. Its row identifies the override.
The default attempt stays in the raw directory and summary.
A calibration timeout or insufficient screen samples trigger one retry
with up to six seconds to calibrate and a five-second playback warm-up.
The report shows the first valid measurement. If neither attempt meets
the sampling criteria, it withholds FPS and shows the first attempt
with a visible frame if available. The report marks retries and keeps
all metrics on a row from the same attempt.

## Select a workload

- Use `--start 2.5` to begin 2.5 seconds into the source. Use `--synthetic`
  instead of `--input` for an offline moving test pattern.
- Repeat `--width` (3840, 2560, 1920, 1280), `--terminal` and `--profile`
  (SW, Half, HW) to select subsets. `--output` changes the destination.
- Use `--report path/to/run-directory` to recompute the Markdown and
  summary from a completed run without launching terminals. `--credit`
  records source information in the run metadata. Adding
  `--retry-insufficient` also runs pending five-second retries. Use the
  original build and system for those measurements.
- Run `python3 -B tests/bench/test_matrix.py` to check marker validation,
  timing, accounting, retries and report structure without playback.

## Profiles and accounting

SW uses software video decoding without a CPU quota. Half adds a shared
50% CPU quota. HW requests libmpv auto-copy without a CPU quota. The
helper logs the actual decoder during playback. A software fallback,
mixed readings and missing data are labelled separately.

All profiles set `MEDIA_NVIM_BENCH_AUTO_THREADS=1` for the benchmark
helper. It requests automatic video threading (`vd-lavc-threads=0`)
and reports zero in `ready.workers`. The runner verifies the setting at
shutdown. The normal viewer still defaults to one video worker. Audio and
zimg use one worker each. No profile sets CPU affinity or LP_NUM_THREADS.
The runner records process affinity and ancestor quotas and flags inherited
limits. A missing `cpu.max` means the CPU controller has no local quota
at that cgroup level. Ancestors can still impose one. Libraries choose
how many threads to run.

Every trial uses private Xvfb at 3840×2160. Foot runs inside nested Weston.
Mesa software rendering keeps terminal graphics separate from the decoder
comparison. An llvmpipe worker identifies software GL.
Unconfirmed means the terminal had no identified llvmpipe worker.
The observer calibrates 120×34 visible cells in a 120×36 editor using
stripes and a bottom-right reference. See `summary.json` for viewer
dimensions, calibration positions and terminal GL identification.

CPU percentage is 100 × CPU seconds / elapsed seconds. One logical CPU
at full use is 100%. The scope includes the verified terminal, editor,
helper and auxiliary processes. Per-process values use procfs ticks,
so component totals can differ from the cgroup total. Xvfb, Weston and
observer CPU are separate. Short measurements can straddle quota periods.
The half-CPU runs limit aggregate CPU time without emulating a particular
slower processor.

GPU and decoder busy are device-wide NVIDIA NVML point readings from
device 0. Values include unrelated activity. The report shows mean GPU
utilization over the same interval as CPU and screen readings. See
`summary.json` for decoder usage, sample counts, per-process CPU and
display costs.
The observer polls every 250 ms. Decoder sampling windows are retained
in the raw data and may be shorter than the polling interval. Unsupported
counters appear as dashes. A measured zero does not rule out work between
polls.

## Frame timing

The observer reads one X11 scanline approximately every 6 ms, starting
before video open. First ms runs from the open call to the first matching
visible ID. A 2.5 s warm-up after helper launch precedes a two-second
steady interval. In the summary JSON, `seconds` is the actual interval length.
`sent` counts submissions. `updates` counts each new high ID, starting
with the highest ID visible before measurement. FPS divides that count by
elapsed seconds. Update timings use intervals between those changes.
The summary shows the 95th percentile. The summary JSON also includes the median.
Uneven delivery near the interval boundaries can put 61 transitions
in two seconds of 30 fps video. The report leaves these rates uncapped.

A valid sample requires all 20 marker bits, matching references,
complements and a previously submitted ID. An exclamation mark flags
a measurement issue. See `issues` in `summary.json` for invalid samples,
reversals, gaps over one frame and
other measurement warnings. The report withholds FPS for a
missing baseline, at least half invalid samples or fewer than 30 samples
per second. Repeated IDs never count as changes. Screen sampling can miss
brief frames. It measures one strip and excludes physical panel latency.
Use the [audio benchmark](BENCHMARK.md) for sound timing.

## Isolate rendering costs

For a single control pass, run these commands from the Nix shell after
building the release helper. Set `clip` to a generated `marked.mp4`.
Use a new output directory for each trial.

```sh
python3 -B tests/bench/matrix.py "$clip" target/control/headless headless max
python3 -B tests/bench/matrix.py "$clip" target/control/direct alacritty max --mode direct --drawings target/control/headless/drawings
python3 -B tests/bench/matrix.py "$clip" target/control/replay alacritty max --mode replay --drawings target/control/headless/drawings
```

The headless path collects helper drawings. Direct and replay send those
drawings at 30 fps to the terminal and through Neovim respectively.
Inspect `result.json` for the process split and screen samples. Use
`--pt 18` to change cell size or `--mode palette` for a color check.
Alacritty also accepts `--zink path/to/vulkan-icd.json` for a separate
terminal GPU control. These passes are outside the main matrix.
