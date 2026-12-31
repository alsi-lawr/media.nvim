# Where 4K playback spends its time

**In the large Alacritty window with software OpenGL, drawing the terminal
was the main bottleneck.** In one three-second uncapped interval Alacritty
used 5.34 CPU seconds, the helper 1.23 and Neovim 0.10. The helper includes
decoding, scaling, conversion and transport. Its own conversion timer
reported 14.1 ms for all 162 drawings over the full 5.5-second run. The
render timer includes waits for presentation and cannot isolate decoder CPU.

The result changes with terminal and pixel size. In st the same source
and viewer took 0.03 terminal CPU seconds and 1.25 helper seconds, with
0.34 seconds of Xvfb work outside the quota. Here the helper was the main
CPU cost. Hardware decoding can help with that cost. It cannot guarantee
a higher display rate. The plugin also asks for a full 120×34 repaint for
each submitted frame, even when only a small area changed.

## Terminals

Each entry below is the first retained run in that configuration. Rates are
distinct visible frame IDs per second. CPU columns show process CPU seconds
in the uncapped three-second interval. The worker processes of a terminal
or editor count with their parent. Xvfb ran outside the playback scope.
Cells are in pixels, including calibration uncertainty at window borders.

| Terminal | Cell | IDs/s uncapped | IDs/s half CPU | Terminal CPU s | Neovim CPU s | Helper CPU s | Xvfb CPU s |
|---|---|---:|---:|---:|---:|---:|---:|
| Alacritty | 31×60 | 26.3 | 4.3 | 5.34 | 0.10 | 1.23 | 0.22 |
| Kitty | 31×60 | 21.0 | 3.3 | 5.70 | 0.11 | 1.19 | 0.07 |
| Xfce Terminal (VTE) | 31×60 | 30.0 | 19.7 | 0.18 | 0.11 | 1.24 | 0.48 |
| st | 31×61 | 30.0 | 30.0 | 0.03 | 0.10 | 1.25 | 0.34 |
| xterm | 31.02×60.06 | 30.3 | 30.0 | 0.09 | 0.11 | 1.19 | 0.21 |
| urxvt | 31.02×61.06 | 30.0 | 30.3 | 0.02 | 0.10 | 1.23 | 0.03 |
| Konsole | 31×59 | 29.9 | 19.3 | 0.59 | 0.11 | 1.21 | 0.20 |
| Ghostty | 31×59 | 11.0 | 1.3 | 5.99 | 0.11 | 1.21 | 0.22 |
| WezTerm | 31×59 | 10.0 | 1.7 | 5.05 | 0.11 | 1.24 | 0.18 |
| Zutty | 30×59 | 9.7 | 1.7 | 5.65 | 0.11 | 1.32 | 0.14 |
| foot on Weston | 31×61 | 30.0 | 15.3 | 0.51 | 0.11 | 1.29 | 0.27 |
| Contour default | 31×60 | unreadable | unreadable | 5.36 | 0.14 | 1.24 | 0.35 |
| Contour with xterm-256color | 31×60 | 23.3 | 3.7 | 5.56 | 0.11 | 1.20 | 0.25 |

The [per-run measurements](tests/bench/matrix.tsv) include the submitted
rates, per-process CPU, scope totals, observer and compositor CPU, actual
sample counts, largest sampling gaps, undecodable samples and skipped IDs.
CPU time in the terminal process alone understates the cost of X11 drawing
when the display server does more work. For example, the constrained VTE
run also used 0.74 CPU seconds in Xvfb. The nested Wayland runs included a
separate Weston process outside the quota. Compare these separately.

Three Alacritty runs gave a median of 26.6 visible IDs/s uncapped
(range 26.3–26.7) and 4.3/s under quota (4.0–4.3). Three half-CPU runs
each gave medians of 30.0/s for st (30.0–30.3), 26.6/s for Xfce Terminal
(19.7–28.3) and 10.0/s for Alacritty at 12 pt (9.6–10.3). Other terminals
had a single run per quota. Small differences are inconclusive.

Each interval had 437–494 screen reads, at most 14.2 ms apart. Under
quota, 114 of 490 Ghostty reads failed validation, 18 of 490 in Zutty and
2 of 491 in WezTerm. Their visible counts could be low. Default Contour
passed `TERM=vt100` to the editor. Literal padding text such as `$<2>`
appeared in the image and 475 of 481 uncapped reads and all 490 constrained
reads failed. A separate run with `TERM=xterm-256color` for Neovim restored
readable IDs. The other runs had no invalid reads. A static half-block
check found the expected upper RGB (85,170,255) and lower RGB (255,0,85)
in every terminal except default Contour. This checks two colours only.

## Isolating costs in Alacritty

The headless consumer returned credit immediately without a terminal or
Neovim. Software decoding delivered 30.0 drawings/s uncapped and 29.6/s
under the half-CPU quota. The helper used 1.22 and 1.21 CPU seconds
respectively. That leaves only about 0.3 seconds per three seconds for
the rest of the constrained playback pipeline.

For a separate control, the client saved the first 165 available drawings
from a headless run. Both replay paths used those bytes, paced against
absolute 30 Hz deadlines. One wrote straight to the terminal. The other
sent the same bytes through Neovim's virtual terminal. Both omitted video
decoding and the plugin's normal credit exchange. Neovim can rewrite
or combine terminal output, so the final PTY streams can differ.

| Half-CPU replay | 31×60 px cells | 10×19 px cells |
|---|---:|---:|
| Direct to terminal | 7.7/s | 30.3/s |
| Through Neovim | 7.0/s | 30.3/s |

Both large-cell replays repeated within 0.1 visible updates/s. All four
configurations submitted 29.6–30.3 drawings/s. Reducing cell size cut the
number of pixels by a factor of 9.8 while retaining the same 4,080 cells
and input drawings. Even the direct replay could not sustain 30 visible
updates/s at the larger pixel size. Neovim adds some cost but removing it
alone would leave the main problem. In live playback, shrinking the font
also helped, though decoding still competed for CPU time.

Without a quota the two large direct replays reached 24.0–28.6/s and
the virtual terminal replays reached 20.0–27.0/s. These ranges overlap.
The common recorded sequence omitted source ID 91. Replays retained the
gap and paced the available drawings.

### Changing the GPU workload

The terminal renderer and video decoder can use the GPU independently.
The following are first runs at 31×60 px per cell. The helper kept its
software render context throughout. Each rate pair gives submissions then
visible IDs per second.

| Terminal GL | Video decoder | Uncapped | Half CPU | Uncapped helper CPU s | Uncapped terminal CPU s |
|---|---|---:|---:|---:|---:|
| llvmpipe | software | 30.0 / 26.3 | 9.3 / 4.3 | 1.23 | 5.34 |
| llvmpipe | NVDEC copy | 30.0 / 23.3 | 19.3 / 4.3 | 0.49 | 4.91 |
| Zink | software | 30.0 / 10.7 | 9.3 / 2.7 | 1.23 | 3.02 |
| Zink | NVDEC copy | 29.7 / 9.7 | 26.3 / 3.3 | 0.54 | 3.01 |

The helper repeatedly reported `nvdec-copy` during the opt-in runs.
Three half-CPU runs with NVDEC and llvmpipe submitted 19.3–25.0/s and
displayed a median of 5.0/s (4.3–5.3). Software decoding in the same
profile submitted 9.0–9.7/s. Sending more frames yielded a much smaller
visible benefit. Both glxinfo and Alacritty identified Zink using Vulkan on a GeForce
RTX 5080 with NVIDIA driver 621.73.07. The two software-decode Zink
runs reached 10.7–11.3 visible IDs/s uncapped and 2.7–3.0/s constrained.
Despite lower uncapped terminal CPU cost, this particular GPU path was
slower. It includes a translation layer and presentation to a CPU-backed
Xvfb display. The test does not isolate the transfer cost or predict
native desktop GPU performance.

## What to try first

1. Reduce the pixel area or try another terminal. With the same cell
   count, smaller text reduces pixel work. The usual 1,920-cell default
   also draws fewer cells than this 4,080-cell stress test.
2. Try [hardware decoding](README.md#optional-hardware-video-decoding)
   when the helper dominates CPU time. Verify the active decoder. On
   a tight CPU budget, reducing the input resolution also helps.
3. For future implementation work, measure partial repaints and less
   frequent submissions under sustained load. A successful channel write
   can precede display by several frames. These tests do not establish
   how much either change would save.

## Measurement method

- Linux on a Ryzen 9 9950X3D, 32 logical CPUs, Neovim 0.13.0 and libmpv
  0.42.0. The [Nix shell](tests/terminals.md) pins the terminal versions.
  The fixture is an eight-second silent 3840×2160 H.264 test pattern at
  30 fps with changing hue. The moving area and complexity of real clips
  vary. Audio sync was measured separately in [the original benchmark](BENCHMARK.md).
- The editor reported 120 columns and 36 rows. The viewer reported
  120×34 cells, or 120×68 colour samples. The shell requested DejaVu Sans
  Mono at 38 pt or its 96 DPI pixel equivalent. The runner measured the
  resulting cell size from ten white stripes. On the 4352×2560 private
  Xvfb root the Alacritty image occupied 3720×2040 pixels. The larger
  root leaves space for terminal borders. The foot test used private
  Weston with a pixman renderer inside Xvfb.
- Software runs forced llvmpipe for GL with two workers. GL terminals
  had llvmpipe threads and the private display reported llvmpipe.
  A dash in the GL column indicates no such terminal threads. The runner
  checked the actual terminal process, editor and helper in one transient
  systemd scope. The kernel reported no CPU cap or 50,000 µs per 100,000 µs
  period shared across cores. This quota limits total CPU time. It cannot
  reproduce slow hardware, GPU throughput or memory bandwidth.
- The interval starts 1.5 seconds after launching the helper or starting
  replay. CPU times use user plus system ticks from procfs and scope
  totals use cgroup v2. Ticks are coarse and totals include auxiliary
  services. Screen sampling and display servers ran outside the scope.
  The observer used 0.008–0.059 CPU seconds for screen sampling runs.
  Timings use monotonic clocks. The retained 60 intervals ran serially.
  Setup trials, a run overlapping a diagnostic capture and runs using
  an earlier calibration that overestimated white-background cell heights
  were excluded. The affected configurations were rerun in isolation.
- A scanline near the fifth cell row carries two references on each
  side, eight ID bits and their inverses. The observer read it every
  6 ms plus X11 query time. It rejected ambiguous brightness, invalid
  references, mismatched complements and out-of-range IDs. Drawings were
  independently decoded from the same row after each channel write.
  The first visible ID can predate the interval and the final submission
  may appear afterward. This explains counts just above 30/s or small
  differences across interval boundaries.
- In the TSV, `distinct` counts submitted IDs and `count` counts observed
  IDs. `submit_gap` and `gap` count absent integers inside each respective
  ID range. `unseen` counts submitted IDs absent from the observations
  within the visible range. It includes brief frames the observer might
  have missed. A small ID range can also mean playback progressed slowly.
  The marker checks one strip, so it cannot prove the entire frame
  finished painting, or measure physical panel latency.

## Reproduce

From the checkout in `nix develop`, use a systemd user session with
delegated CPU and memory controllers. The full series takes several
minutes and writes logs into a new directory. To include the GPU terminal
comparison, set `MEDIA_ZINK_ICD` to the installed hardware Vulkan ICD
JSON path before running. The measured host used
`/run/opengl-driver/share/vulkan/icd.d/nvidia_icd.json`.

```sh
cargo build --locked --release
tests/bench/matrix.sh target/matrix
```

For a single run use the same marked clip and a fresh output path.

```sh
python3 -B tests/bench/matrix.py target/matrix/marked.mp4 target/one alacritty 50
python3 tests/bench/summarize.py target/one
```

The runner leaves `events`, `process.log` and `result.json` per timed run.
Inspect those files if a terminal misses calibration, selects an unexpected
backend or has undecodable samples. The separate palette check records
vertical runs of RGB values and their lengths in `palette.json`.
