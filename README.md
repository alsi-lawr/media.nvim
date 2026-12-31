<div align="center">

<img src="docs/assets/media.svg" width="128" alt="media.nvim logo">

# media.nvim

An image and video viewer for Neovim.

</div>

Preview local images and play videos with sound in a floating window. media.nvim uses libmpv
for playback and draws each frame with coloured half blocks.

## Installation

Tested on Linux with Neovim 0.13 and a true-colour terminal. The native helper needs a Rust toolchain
with support for the 2024 edition, a C linker, pkg-config and the libmpv development files
(mpv 0.42, client API 2.6).

Build the helper from the repository root. The [Nix shell](tests/terminals.md) includes the build tools.

```sh
cargo build --release --locked
```

With [lazy.nvim](https://github.com/folke/lazy.nvim), set `dir` to your local checkout.

```lua
{
	dir = vim.fn.expand("~/dev/media.nvim"),
	lazy = false,
	opts = {
		auto = true,
	},
}
```

With `auto = true`, open a supported local file with `nvim clip.mp4` or `:edit photo.jpg`.
Load the plugin at startup so it can intercept the file before Neovim reads it as text.

Automatic playback is off by default. You can always use `:Media clip.mp4`.
For hardware video decoding, add `hwdec = true` to `opts`.

## Controls

These Normal mode keys apply only in the viewer.

| Key | Action |
|---|---|
| `Space` | Pause or resume |
| `h` or `←` | Seek back 1% of the video length |
| `l` or `→` | Seek forward 1% of the video length |
| `q` | Close the viewer |

Hold a seek key to repeat it. If the duration is unknown, each step is one second.

## Preview

<div align="center">

<img src="docs/assets/portrait.webp" alt="media.nvim playing a video of a woman facing the camera">

<p>Video by <a href="https://www.pexels.com/video/a-woman-looking-at-the-camera-7048987/">Artem Podrez</a> · <a href="docs/vhs/README.md">VHS tape</a></p>

</div>

## Documentation

- [Configuration and playback](tests/editor.md)
- [Build and terminal checks](tests/terminals.md)
- [Terminal benchmarks](benchmarks/terminal-playback.md)

## Development

Run `nix develop --no-update-lock-file .#ci -c bash tests/ci.sh` from the repository root
to build the helper and run the headless checks.
