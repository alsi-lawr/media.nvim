# Terminal playback

This test compares 12 terminals on a private 4K display.
Each terminal has three [decoder and CPU profiles](measurements.md#playback-profiles).
The full test runs 144 trials, one at a time.

## System requirements

- x86-64 Linux with the [Nix development shell](../tests/terminals.md)
- A systemd user session with access to the cgroup v2 CPU controller
- Host drivers and device access for hardware video decode

The shell supplies the test tools. It does not change the host drivers.

## Source video

The reference video is [A woman looking at the camera](https://www.pexels.com/video/a-woman-looking-at-the-camera-7048987/)
by Artem Podrez. The [Pexels license](https://www.pexels.com/license/) applies.
Git does not contain the video.

1. Open the project root.
2. Create the input directory with `mkdir -p benchmarks/input`.
3. Download the 3840×2160 version of the reference video.
4. Save the file as `benchmarks/input/face.mp4`.

For a different video, select at least eight seconds of 3840×2160 SDR footage.
Keep the subject below the top fifteenth of the frame.

## Full test

1. Run the command from the project root.

   ```sh
   nix develop -c python3 -B tests/bench/benchmark.py --input benchmarks/input/face.mp4
   ```

2. Open `benchmarks/report.md`.
3. For the limits of each measurement, see [Playback measurements](measurements.md).

## Test options

| Option | Task |
|---|---|
| `--input PATH` | Select a local video. |
| `--synthetic` | Replace `--input PATH` with this option for an offline test pattern. |
| `--start 2.5` | Start 2.5 seconds into the video. |
| `--width` | Select a source width from the [video sizes](measurements.md#video-sizes). |
| `--terminal` | Select a terminal from `nix develop -c media-term --list`. |
| `--profile` | Select a [profile](measurements.md#playback-profiles). |
| `--output PATH` | Change the output directory. |
| `--credit TEXT` | Record the source credit in `summary.json`. |

For more than one size, repeat `--width`.
Use the same procedure for terminals and profiles.

## Report from a saved run

The test prints the run directory after `Raw data`.
Each `benchmarks/run-*` directory has its own `report.md`.
The report command updates that file and the latest report without playback.

1. Set `run` to the run directory.
2. Run the report command.

   ```sh
   nix develop -c python3 -B tests/bench/benchmark.py --report "$run"
   ```

For a [retry](measurements.md#retries), use the original system and build.
Add `--retry-insufficient` to the report command.

## Report checks

Check the calculations and the report format without playback.

```sh
nix develop -c python3 -B tests/bench/test_matrix.py
```

## Related tests

- [Audio and video synchronization](audio-sync.md)
- [Terminal and Neovim costs](render-cost.md)
- [Headless tests](../tests/terminals.md#build-and-test)
