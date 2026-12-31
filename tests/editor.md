# Neovim lifecycle checks

From the repository root, use Python 3 and Neovim 0.13. The fake helper
writes its controls to a disposable file and does not open media.

```sh
mkdir -p target
export MEDIA_TEST_LOG="$PWD/target/controls.jsonl"
nvim -u NONE -i NONE --headless -l tests/editor.lua
```

Set `MEDIA_FIXTURES` as in [the engine setup](engine.md) and build the release
helper to include the real paused repaint check. Set `MEDIA_HELPER` to the
executable if the build used a custom target directory. For silent testing,
set `MEDIA_NVIM_NULL_AUDIO=1`.

The plugin needs no setup for a release build at `target/release/media-nvim`.
To override defaults, call the following before opening media.

```lua
require('media').setup({
  renderer = 'auto', -- auto, kitty, sixel or cell
  auto = false,  -- intercept local media on startup and :edit
  hwdec = false, -- request auto-copy hardware decoding when true
  workers = 1,  -- video decoder threads, maximum 4
  fps = 30,     -- presentations per second, maximum 30
  cells = 65536, -- maximum area of the viewer in character cells
  keys = {
    close = 'q', pause = '<Space>', loop = 'L',
    seek_back = { 'h', '<Left>' }, seek_forward = { 'l', '<Right>' },
    volume_down = 'j', volume_up = 'k', click = 'left', scrub = 'left',
  },
  -- helper = '/absolute/path/to/media-nvim',
})
```

Each call starts from defaults. Limits must be positive integers. Oversized
values clamp to their maxima. Use `:Media path/to/file` or
`require('media').open(path)`. To open local media with `:edit` or
`nvim path/to/file`, set `auto = true` before Neovim reads the first file.
The automatic viewer checks these extensions without regard to case.

- Image extensions include PNG, JPG, JPEG, GIF, WebP, BMP and APNG
- Video extensions include MP4, M4V, MOV, MKV, WebM, AVI, MPG, MPEG, M2TS, FLV, OGV and 3GP

The viewer uses the current split and hides the source buffer until you press `q`.
Use `Ctrl-w h` and `Ctrl-w l` to move between splits. New files and remote paths
keep their normal handlers.

See [Controls](../README.md#controls) to change or disable a viewer mapping.
Set a smaller `cells` limit to reduce terminal output on large screens.
Press `j` to lower playback volume or `k` to raise it. The level starts at 100%
and changes in steps of 5 percentage points. Check `b:media_volume` for the level.
Click the video to toggle playback. Check `b:media_paused` for the current state.
Each video starts with repeat off. When you enable repeat, the progress bar shows
`LOOP` if there is room. Check `b:media_loop` for the current setting.

Opening another file replaces the viewer. Leaving the tab or closing the viewer
stops playback. To close it from Lua, call `require('media').close()`.

Use `:MediaRenderer sixel` or `require('media').renderer('sixel')` to switch
without restarting playback. This selection also applies to subsequent files
until you call `setup` again. Check `b:media_renderer` after the terminal replies.

| Renderer | Output |
|---|---|
| `auto` | Prefer Kitty, then SIXEL, then cells. |
| `kitty` | 24-bit RGB, scaled to the viewer. |
| `sixel` | 256 colours, scaled to the viewer up to 4096 × 2304 pixels. |
| `cell` | Two samples per character cell, 64 colours. |

Native renderers scale from a source of up to 640 × 384 pixels. In XTerm, the viewer
uses `maxGraphicSize` (default 1000 × 1000) to prevent clipping. The viewer uses cells in tmux,
GNU Screen and headless sessions, with multiple UIs, or when the requested
protocol does not respond within 150 ms.

With a viewer focused, inspect `b:media_hwdec_requested` and
`b:media_hwdec`. For example, `auto-copy` with `no` indicates software
fallback, and `unknown` means no reading is available. Check these
after playback starts. The helper samples the active decoder again
during playback. See the [wire protocol](protocol.md).
