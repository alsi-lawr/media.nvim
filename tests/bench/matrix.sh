#!/usr/bin/env bash
# Run serially. Keep one headless recording as the common replay input.
set -eu
dir=${1:?supply a fresh results directory}
mkdir "$dir"
tests/bench/marked.sh "$dir/marked.mp4"
run() {
  local name=$1
  shift
  python3 -B tests/bench/matrix.py "$dir/marked.mp4" "$dir/$name" "$@"
}
terms=(alacritty kitty ghostty wezterm foot xfce4-terminal konsole st xterm urxvt zutty contour)
for term in "${terms[@]}"; do
  run "rgb-$term" "$term" max --mode palette
  for q in max 50; do run "$term-$q" "$term" "$q"; done
done
run rgb-compatible contour max --mode palette --terminfo xterm-256color

for q in max 50; do
  run "compatible-$q" contour "$q" --terminfo xterm-256color
  run "head-$q" headless "$q"
  run "small-$q" alacritty "$q" --pt 12
  run "hardware-$q" alacritty "$q" --mode hardware
  if [[ -n ${MEDIA_ZINK_ICD:-} ]]; then
    run "zink-$q" alacritty "$q" --zink "$MEDIA_ZINK_ICD"
    run "both-$q" alacritty "$q" --zink "$MEDIA_ZINK_ICD" --mode hardware
  fi
done
for mode in direct replay; do
  for q in max 50; do
    for trial in "" -2; do
      run "$mode-$q$trial" alacritty "$q" --mode "$mode" --drawings "$dir/head-max/drawings"
    done
  done
  run "$mode-small-50" alacritty 50 --pt 12 --mode "$mode" --drawings "$dir/head-max/drawings"
done
for trial in 2 3; do
  for q in max 50; do
    run "alacritty-$q-$trial" alacritty "$q"
    if [[ $trial == 2 && -n ${MEDIA_ZINK_ICD:-} ]]; then
      run "zink-$q-$trial" alacritty "$q" --zink "$MEDIA_ZINK_ICD"
    fi
  done
  run "xfce4-terminal-50-$trial" xfce4-terminal 50
  run "st-50-$trial" st 50
  run "hardware-50-$trial" alacritty 50 --mode hardware
  run "small-50-$trial" alacritty 50 --pt 12
done
python3 tests/bench/summarize.py "$dir"/*/ > "$dir/matrix.tsv"
