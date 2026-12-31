#!/bin/sh
set -eu
# Keep the raw terminal grid at native size. The VHS frame export stores
# the window bar and corner mask separately at the browser viewport size.
frames=target/portrait-frames
ffmpeg -v error -y -framerate 20 -i "$frames/frame-text-%05d.png" \
  -i "$frames/bar.png" -i "$frames/mask.png" \
  -framerate 20 -loop 1 -i docs/vhs/window-shadow.png \
  -filter_complex '
    [0]pad=960:592:0:16[screen];
    [1]crop=960:16:iw-960:0[bar];
    [screen][bar]overlay=format=rgb[window];
    [2]scale=960:592:flags=neighbor[mask];
    [window][mask]alphamerge[rounded];
    [3][rounded]overlay=40:40:format=rgb:shortest=1,format=bgra' \
  -c:v libwebp_anim -lossless 1 -loop 0 docs/assets/portrait.webp
