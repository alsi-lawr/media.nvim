#!/usr/bin/env bash
set -eu
# 30 fps, 360 frames. Top strip has two flashes, a nine-bit frame ID and a white reference.
filter='drawbox=x=0:y=0:w=640:h=96:color=black:t=fill,drawbox=x=600:y=0:w=40:h=96:color=white:t=fill'
filter+=',drawbox=x=0:y=0:w=80:h=96:color=white:t=fill:enable=lt(mod(n\,30)\,4)'
filter+=',drawbox=x=80:y=0:w=80:h=96:color=white:t=fill:enable=lt(mod(n\,30)\,1)'
for bit in {0..8}; do
  filter+=",drawbox=x=$((160+48*bit)):y=0:w=48:h=96:color=white:t=fill:enable=bitand(n\,$((1<<bit)))"
done
ffmpeg -y -v error -filter_threads 1 -f lavfi -i 'testsrc2=size=640x360:rate=30:duration=12' \
  -f lavfi -i 'aevalsrc=if(lt(mod(t\,1)\,0.04)\,0.2*sin(2*PI*880*t)\,0):s=48000:d=12' \
  -vf "$filter" -c:v ffv1 -threads 1 -c:a pcm_s16le "$1/bench.mkv"
