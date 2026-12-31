# Audio and video synchronization

This test compares the time of each flash with the time of a tone.
It uses Alacritty and Kitty. Each trial has a private display and a
private PulseAudio server.

## System requirements

- The [Linux development shell](../tests/terminals.md)
- A systemd user session with access to the cgroup v2 CPU and memory controllers
- A short project path for the audio socket

The shell supplies the test tools.

- Bash and Python 3
- FFmpeg with libx264
- Xvfb, libX11 and xdotool
- Alacritty, Kitty and Mesa llvmpipe
- PulseAudio with `pulseaudio` and `parec`

The shell sets `MEDIA_X11` to the absolute path of `libX11.so.6`.
The absolute path of each audio socket must contain fewer than 104 characters.

## Test procedure

1. Open the project root.
2. Start the shell with `nix develop`.
3. Build the release helper.

   ```sh
   cargo build --release --locked
   export MEDIA_HELPER="$PWD/target/release/media-nvim"
   ```

4. Generate the test files.

   ```sh
   export MEDIA_FIXTURES="$PWD/target/fixtures"
   tests/fixtures.sh "$MEDIA_FIXTURES"
   tests/bench/fixture.sh "$MEDIA_FIXTURES"
   ```

5. Create a directory for this test.

   ```sh
   mkdir -p benchmarks/audio
   out=$(mktemp -d benchmarks/audio/run-XXXXXXXX)
   ```

6. Run the trials.

   ```sh
   unset MEDIA_NVIM_NULL_AUDIO
   for terminal in alacritty kitty; do
     for quota in baseline 100 50; do
       python3 tests/bench/run.py "$terminal" "$quota" 30 "$out/$terminal-$quota"
     done
     python3 tests/bench/run.py "$terminal" 50 15 "$out/$terminal-low"
   done
   ```

7. Print the [audio measurements](measurements.md#audio-offset).

   ```sh
   python3 tests/bench/report.py "$out"/alacritty-* "$out"/kitty-*
   ```

8. If a check fails, read `process.log` and `viewer.log` in the trial directory.

## Viewer shutdown

Check that the viewer releases its resources after each test cycle.

```sh
MEDIA_NVIM_NULL_AUDIO=1 nvim --headless -u NONE -i NONE -l tests/bench/lifecycle.lua
```
