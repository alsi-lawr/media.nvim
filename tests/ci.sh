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
luacheck lua plugin tests/bench/matrix.lua --std luajit --globals vim
nvim -u NONE -i NONE --headless -l tests/editor.lua
nvim -u NONE -i NONE --headless -l tests/bench/lifecycle.lua
nvim --headless -i NONE -n -u tests/auto.lua "$MEDIA_FIXTURES/still.png"
