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

The viewer fills the window where you opened the file. Other splits stay visible.
Press `k` to shrink the viewer or `j` to enlarge it. It keeps the same proportion
when you resize the split or terminal.

| Default | `keys` option | Action |
|---|---|---|
| `Space` | `pause` | Pause or resume |
| Left click on video | `click` | Pause or resume |
| `h` or `←` | `seek_back` | Seek back 1% |
| `l` or `→` | `seek_forward` | Seek forward 1% |
| `j` / `k` | `zoom_in` / `zoom_out` | Enlarge or shrink the viewer (20% to 100%) |
| `L` | `loop` | Toggle repeat for this video |
| Left mouse button | `scrub` | Click or drag the progress bar to seek |
| `q` | `close` | Close the viewer |

Hold a seek key to repeat it. If the duration is unknown, each step is one second
and the progress bar stays hidden. Use `:set mouse=a` if mouse input is off.

Set `keys` in your plugin options. A key or list replaces the defaults for that action.
Use `false` to disable a mapping. For `click` and `scrub`, use `"left"`, `"middle"`, `"right"` or `false`.

```lua
keys = {
	zoom_in = "+",
	zoom_out = "-",
	loop = "r",
	close = { "q", "<Esc>" },
	scrub = "right",
},
```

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
