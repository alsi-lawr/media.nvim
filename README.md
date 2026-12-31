<div align="center">

<img src="docs/assets/media.svg" width="128" alt="media.nvim logo">

# media.nvim

An image and video viewer for Neovim.

</div>

Preview local images and play videos with sound in a floating window. media.nvim uses libmpv
for playback. It selects Kitty graphics, SIXEL or coloured half blocks to suit your terminal.

## Installation

Use Neovim 0.13 or later on x86-64 Linux with glibc 2.34 or later, a true-colour terminal,
`curl` and the libmpv runtime (mpv 0.42 or later).
On NixOS, enable `programs.nix-ld` and add `pkgs.mpv-unwrapped` to `programs.nix-ld.libraries`.

Both configurations select the [latest release](https://github.com/alsi-lawr/media.nvim/releases/latest)
and download its prebuilt helper on install and update.

### lazy.nvim

```lua
{
	"alsi-lawr/media.nvim",
	version = "*",
	lazy = false,
	opts = { auto = true },
}
```

### vim.pack

```lua
vim.pack.add({
	{ src = "https://github.com/alsi-lawr/media.nvim", version = vim.version.range("*") },
})
require("media").setup({ auto = true })
```

## Usage

With `auto = true`, open a supported local file with `nvim clip.mp4` or `:edit photo.jpg`.
Load the plugin at startup so it can intercept the file before Neovim reads it as text.

Automatic playback is off by default. You can always use `:Media clip.mp4`.
For hardware video decoding, set `hwdec = true` alongside `auto`.

### Renderer

Use `:MediaRenderer auto`, `:MediaRenderer kitty`, `:MediaRenderer sixel` or `:MediaRenderer cell`
to switch during playback. Check the active renderer with `:echo b:media_renderer`.

Set `renderer = "auto"` (the default) to try Kitty graphics first, then SIXEL, then cells.
If the terminal does not confirm support for a requested protocol, the viewer uses cells.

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

<a href="docs/assets/media-renderers.webm">
  <img src="docs/assets/portrait.webp" alt="Watch media.nvim switch between cells, SIXEL and Kitty graphics">
</a>

<p><a href="docs/assets/media-renderers.webm">Compare cells, SIXEL and Kitty graphics in WezTerm</a> · WebM · 12 s</p>

<p>Video by <a href="https://www.pexels.com/video/a-woman-looking-at-the-camera-7048987/">Artem Podrez</a> · <a href="docs/vhs/README.md">VHS tape</a></p>

</div>

## Documentation

- [Configuration and playback](tests/editor.md)
- [Build and terminal checks](tests/terminals.md)
- [Cell renderer benchmarks](benchmarks/) · [Run the benchmark](benchmarks/terminal-playback.md)

## Development

Run `nix develop --no-update-lock-file .#ci -c bash tests/ci.sh` from the repository root
to build the helper and run the headless checks.
