# Synthetic terminal check

In each true-colour terminal, use Neovim 0.13 with at least 80 columns and
26 rows. Run from the project root.

```sh
cargo test --test cells
export MEDIA_PATTERN=target/pattern MEDIA_RESULT=target/pattern.log
mkdir -p target
cargo run --release --example pattern > "$MEDIA_PATTERN"
nvim -u NONE -i NONE -n -c 'luafile tests/pattern.lua'
tail "$MEDIA_RESULT"
```

The 80×24 drawing should show red above blue in each row, then a white
stripe moving left over changing palette pairs. The last repaint shrinks
to 41×13 and clears the remaining area. The normal-mode cursor may cover
one cell. Each cell is assumed twice as tall as wide.

The harness verifies all buffer rows on each submission and logs the
cumulative number of distinct Neovim screen attribute IDs. The 4×4×4 RGB
cube has at most 4,096 foreground/background pairs. The elapsed time
includes deliberate waits. Inspect the terminal separately to check
actual motion and colours.
