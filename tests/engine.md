# Engine harness

Use Linux, a Rust 2024 toolchain, a C linker, pkg-config and the development
package for system libmpv (mpv 0.42, client API 2.6, software renderer and
zimg enabled). The native library must be on the runtime loader path. The
fixtures additionally need Bash and FFmpeg with libx264. The Rust tests
open the files directly through the library.

Run from the project root with a disposable fixture directory.

```sh
pkg-config --modversion mpv
cargo build --locked
export MEDIA_FIXTURES="$PWD/target/fixtures"
tests/fixtures.sh "$MEDIA_FIXTURES"
cargo test --locked --test engine -- --include-ignored --nocapture
```

The script overwrites its named outputs. On NixOS expose the mpv development
output's `lib/pkgconfig` via `PKG_CONFIG_PATH` and the runtime output's `lib`
via `LD_LIBRARY_PATH` if necessary. With a broken Rustup lld wrapper, set
`RUSTFLAGS="-C linker-features=-lld"` to select the system linker.

Tests use an 81×55 RGB surface with 64-byte alignment and a 384-byte row
stride. The audio test uses libmpv's timed null sink, so it exercises PCM
decoding and playback timing without making noise. It cannot measure audible
sync. First-frame times include engine creation and event polling. The
shutdown measurement covers stopping playback, joining the render thread,
freeing its context and destroying the client.

Video decoding defaults to one worker with an explicit range of 1–4.
Audio decoding and zimg each use one worker. These settings do not limit
the total thread count of libmpv. Render timings include libmpv's wait for
the target time. The renderer replaces any pending output, including while
the consumer is asleep. EOF and pause events can arrive in either order.
Playback keeps the last frame and permits seeking back.
