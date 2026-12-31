# Audio and video timing checks

The 640×360 FFV1/PCM fixture encodes a frame ID in a strip. One-frame
and four-frame flashes coincide with a tone every second. The observer
samples the Xvfb screen and a private PulseAudio monitor against the
same monotonic clock. These offsets include sampling and scheduling
uncertainty and exclude physical panel and speaker latency.

Each terminal, editor and helper share a systemd scope. The quotas
100 and 50 allow one logical CPU and half a CPU respectively. The
display server, audio server and observer run outside the scope.
Use the [4K matrix](MATRIX.md) for terminal and decoder comparisons.

## Run

Use the [release build](tests/terminals.md#build-and-test) and run from the checkout. The Linux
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
