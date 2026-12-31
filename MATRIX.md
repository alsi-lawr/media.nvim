# Terminal playback matrix

Use the [Nix shell](tests/terminals.md) and a systemd user session with
delegated CPU and memory controllers. The runner writes to a new directory.
To test hardware terminal rendering through Zink, export `MEDIA_ZINK_ICD`
with the absolute path to the hardware Vulkan ICD JSON file.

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

The eight-second 3840×2160 H.264 fixture has 240 frame IDs. A horizontal
scanline contains fixed references, eight ID bits and their complements.
Compare submitted and visible IDs over the same three-second interval
starting 1.5 seconds after launch. The editor and terminal share a
systemd scope with the helper. The observer and display server run
outside that scope.

In the TSV, `distinct` counts submitted IDs and `count` counts observed
IDs. `submit_gap` and `gap` count absent integers inside each respective
ID range. `unseen` counts submitted IDs absent from the observations
within the visible range. Brief frames may escape sampling. The marker
measures one strip and cannot establish complete screen refresh or
physical display latency.
