#!/usr/bin/env bash
set -eu

export MEDIA_HELPER="$PWD/target/release/media-nvim"
export MEDIA_FIXTURES="$PWD/target/fixtures"
export MEDIA_TEST_LOG="$PWD/target/controls.jsonl"
export MEDIA_NVIM_NULL_AUDIO=1
export TERM=xterm-256color

cargo fmt --check
cargo clippy --locked --release --all-targets -- -D warnings
cargo build --locked --release
tests/fixtures.sh "$MEDIA_FIXTURES"
cargo test --locked --release --all-targets -- --include-ignored
python3 -B tests/bridge.py "$MEDIA_HELPER" "$MEDIA_FIXTURES"
python3 -B tests/bench/test_matrix.py
luacheck build.lua lua plugin tests/bench/matrix.lua --std luajit --globals vim
nvim -u NONE -i NONE --headless -l tests/editor.lua
nvim -u NONE -i NONE --headless -l tests/graphics.lua
nvim -u NONE -i NONE --headless -n -c "luafile tests/controls.lua"
nvim -u NONE -i NONE --headless -l tests/bench/lifecycle.lua
nvim --headless -i NONE -n -u tests/auto.lua "$MEDIA_FIXTURES/still.png"

# Replace the Nix store paths with the standard x86-64 Linux loader.
asset="$PWD/target/media-nvim-linux-x86_64"
cp "$MEDIA_HELPER" "$asset"
patchelf --set-rpath '' "$asset"
patchelf --remove-rpath --set-interpreter /lib64/ld-linux-x86-64.so.2 "$asset"
strip "$asset"

# Use the pinned loader and libmpv to test the portable binary on the build host.
loader=$(patchelf --print-interpreter "$MEDIA_HELPER")
libdir=$(pkg-config --variable=libdir mpv)
cat >target/run-asset <<EOF
#!/bin/sh
exec "$loader" --library-path "$libdir" "$asset" "\$@"
EOF
chmod +x target/run-asset
python3 -B tests/bridge.py "$PWD/target/run-asset" "$MEDIA_FIXTURES"
