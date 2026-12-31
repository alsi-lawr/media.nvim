# media.nvim

Open a local photo or video in a floating Neovim window. A Rust helper
uses system libmpv for software decoding, playback timing and audio.
Neovim displays colour half-blocks in a virtual terminal. There is no
external player window and no runtime dependency on a player CLI.

## Install

Tested on Linux with Neovim 0.13, Alacritty and Kitty. Use a true-colour
terminal with a monospace font that renders `▀` at one cell wide. Enable
`termguicolors` in Neovim if it isn't detected automatically.

Install a recent stable Rust toolchain, a C linker, pkg-config and the
development files for mpv 0.42 or later (client API 2.6, software
renderer and zimg). The runtime loader must also find `libmpv.so.2`.
From the plugin checkout, build the helper.

```sh
pkg-config --modversion mpv
cargo build --locked --release
ldd target/release/media-nvim | grep libmpv
```

Add this directory to your Neovim runtime path, for example by placing
the checkout at `~/.local/share/nvim/site/pack/local/start/media.nvim`.
Restart Neovim. No Lua setup is required. After updating the plugin,
rebuild the helper from the same checkout.

On NixOS, one way to build with an existing Rust toolchain and pkg-config is

```sh
mpv_dev=$(nix build --no-link --print-out-paths 'nixpkgs#mpv-unwrapped^dev')
export PKG_CONFIG_PATH="$mpv_dev/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
cargo build --locked --release
```

If Rustup's bundled lld wrapper points to a missing Nix path, set
`RUSTFLAGS="-C linker-features=-lld"` for that build. See the
[engine checks](tests/engine.md) for runtime loader settings.

## View a file

```vim
:Media ./video with spaces.mp4
:lua require('media').open('/path/to/photo.jpg')
```

Use filename completion or `fnameescape()` for Ex special characters.
The Lua API takes an unescaped UTF-8 path.

| Viewer key | Action |
|---|---|
| Space | Pause or resume |
| ← / → | Seek back or forward five seconds |
| q | Close |

Opening another file replaces the viewer. Leaving the tab or closing
the viewer stops playback. A still remains visible. At the end of a
video the last frame stays open so you can seek back. To close from
Lua, call `require('media').close()`.

## Resource limits

The defaults are one video decoder worker, a 30 fps presentation limit
and 1,920 cells. The hard maxima are 4 workers, 30 fps and 4,096 cells.
Each setup call starts from defaults. Use positive integers. Oversized
values clamp to the maxima. To reduce drawing work, try

```lua
require('media').setup({
  fps = 15,
  -- cells = 960, -- also reduce the size of the viewer
  -- helper = '/path/to/media-nvim', -- for a custom Cargo target directory
})
```

The helper keeps playback and audio running when the editor is slow.
It skips superseded drawings and waits for the editor to accept each
frame. These limits govern presentation and decoder workers. The
terminal may still use its own graphics acceleration. There is no hard
CPU quota in normal use.

## Limits and verification

- Each cell shows two colours from a 64-colour palette. An 80×24 window
  holds 80×48 samples. The display assumes a cell is twice as tall as
  wide. Other font proportions can stretch the image. The normal-mode
  cursor can obscure one cell.
- Use local regular files. URLs, playlists, sidecar tracks and scripts
  are disabled. Tested formats include PNG, JPEG, H.264 MP4 and FFV1
  Matroska with PCM audio. Other formats depend on the helper's
  [demuxer allowlist](src/engine.rs) and the installed codecs.
- The helper decodes source frames even at small display sizes. Large or
  demanding inputs can exceed the resources of a slower computer.
  [Benchmark results](BENCHMARK.md) cover a generated 640×360 clip and
  two terminals under shared CPU quotas.
- The [protocol](tests/protocol.md), [renderer](tests/pattern.md) and
  [editor](tests/editor.md) checks can run separately.
