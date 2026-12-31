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
	cmd = "Media",
}
```

Run `:Media clip.mp4` or `:Media photo.jpg` from the directory that contains your file.
Software decoding is the default. Add `opts = { hwdec = true }` to the plugin spec to request
hardware video decoding.

## Controls

These Normal mode keys apply only in the viewer.

| Key | Action |
|---|---|
| `Space` | Pause or resume |
| `←` / `→` | Seek back or forward five seconds |
| `q` | Close the viewer |

## Preview

<div align="center">

<img src="docs/assets/sunset.png" alt="A sailboat on a lake at sunset, shown in 120 × 34 Neovim cells">

</div>

## Documentation

- [Configuration and playback](tests/editor.md)
- [Build and terminal checks](tests/terminals.md)
- [Terminal benchmarks](benchmarks/terminal-playback.md)

## Development

Run `nix develop --no-update-lock-file .#ci -c bash tests/ci.sh` from the repository root
to build the helper and run the headless checks.
