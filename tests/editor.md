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
  hwdec = false, -- request auto-copy hardware decoding when true
  workers = 1,  -- video decoder threads, maximum 4
  fps = 30,     -- presentations per second, maximum 30
  cells = 1920, -- displayed character cells, maximum 4096
  -- helper = '/absolute/path/to/media-nvim',
})
```

Each call starts from defaults. Limits must be positive integers. Oversized
values clamp to their maxima. Use `:Media path/to/file` or
`require('media').open(path)`. Press Space to pause or resume, the left
or right arrow to seek five seconds and q to close. These mappings belong
only to the viewer buffer. Opening another file replaces the viewer.
Leaving the tab or closing the viewer stops playback. The Lua equivalent
is `require('media').close()`.

With a viewer focused, inspect `b:media_hwdec_requested` and
`b:media_hwdec`. For example, `auto-copy` with `no` indicates software
fallback, and `unknown` means no reading is available. Check these
after playback starts. The helper samples the active decoder again
during playback. See the [wire protocol](protocol.md).
