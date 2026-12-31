#!/usr/bin/env bash
# 240 frame IDs, with complementary bits and fixed references at both ends.
set -eu
filter='hue=h=60*t,drawbox=x=0:y=0:w=3840:h=448:color=black:t=fill'
for i in 0 19; do
  filter+=",drawbox=x=$((192*i)):y=0:w=192:h=448:color=white:t=fill"
done
for bit in {0..7}; do
  test="bitand(n\,$((1<<bit)))"
  filter+=",drawbox=x=$((192*(2+bit))):y=0:w=192:h=448:color=white:t=fill:enable=$test"
  filter+=",drawbox=x=$((192*(10+bit))):y=0:w=192:h=448:color=white:t=fill:enable=not($test)"
done
ffmpeg -v error -filter_threads 2 -f lavfi -i 'testsrc2=size=3840x2160:rate=30:duration=8' \
  -vf "$filter" -c:v libx264 -preset veryfast -crf 18 -threads 6 -pix_fmt yuv420p "$1"
