# Linux terminal development shell

Run `nix develop` from the checkout on x86-64 Linux with flakes enabled.
The first run downloads the pinned Nix packages. Cargo also needs access
to the crates in `Cargo.lock` or a populated cache. The shell provides
Rust 2024 tooling, the C linker, mpv development files and Neovim. The
helper links to the packaged libmpv.

The `build.rs` script uses `pkg-config` to check `mpv.pc` for client API
version 2.6 or later. It gives Cargo the native library search paths.
The `libmpv2-sys` crate requests the mpv library.

## Build and test

Run the headless CI checks with `nix develop --no-update-lock-file .#ci -c bash tests/ci.sh`.
They build the release helper, generate fixtures and run the Rust, Lua,
Python and Neovim checks. No display, GPU or downloaded videos are needed.

To run individual checks and the terminal probes, use the default shell.

```sh
pkg-config --modversion mpv  # client API 2.6
cargo build --release --locked
export MEDIA_HELPER="$PWD/target/release/media-nvim"
export MEDIA_FIXTURES="$PWD/target/fixtures"
export MEDIA_TEST_LOG="$PWD/target/controls.jsonl"
tests/fixtures.sh "$MEDIA_FIXTURES"
cargo test --release --locked --all-targets -- --include-ignored
python3 tests/bridge.py "$MEDIA_HELPER" "$MEDIA_FIXTURES"
MEDIA_NVIM_NULL_AUDIO=1 nvim -u NONE -i NONE --headless -l tests/editor.lua
media-term --check
```

## Try a terminal

```sh
media-term --list
media-term kitty
media-term xterm nvim --clean
```

`--list` shows executable paths. With just a terminal name the launcher
opens Neovim with this checkout on its runtime path. Try
`:Media target/fixtures/silent.mp4`. A command after the name replaces
Neovim. Each run creates a disposable home, XDG profile and session bus.
Save any work outside that temporary home. Interactive runs require a
working display. For foot on X11 the launcher starts a nested Weston.

`--check` needs no desktop. It launches each terminal on a fresh Xvfb
display with software GL, or inside an isolated Weston on that display
for foot. A pass means the Neovim UI ran, found `:Media`, reported its
columns and rows and exited. The check prints diagnostics on failure.
Keep `TMPDIR` short enough for Unix socket paths.

Use the exact binary names from `--list`. To check true colour and
half-block output, run the [synthetic drawing test](pattern.md).

## Benchmarks

- [Terminal playback](../benchmarks/terminal-playback.md)
- [Audio and video synchronization](../benchmarks/audio-sync.md)
- [Terminal and Neovim costs](../benchmarks/render-cost.md)
- [Playback measurements](../benchmarks/measurements.md)
