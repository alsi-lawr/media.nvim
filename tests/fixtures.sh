#!/usr/bin/env bash
set -eu
mkdir -p "$1"
cd "$1"
encode() { ffmpeg -y -v error -filter_threads 1 "$@" -threads 1 "$dest"; }
for dest in still.png 'still with spaces.jpg'; do
  encode -f lavfi -i 'color=red,format=rgb24,scale=481:319,drawbox=x=0:y=170:w=481:h=149:color=blue:t=fill' -frames:v 1
done
dest=alpha.png
encode -f lavfi -i 'color=red@0.0:size=128x128,format=rgba,drawbox=x=0:y=0:w=64:h=64:color=blue@1.0:t=fill:replace=1' -frames:v 1
dest=sync.mkv
encode -f lavfi -i 'testsrc2=size=640x360:rate=24:duration=10' \
  -f lavfi -i 'aevalsrc=if(lt(mod(t\,1)\,0.04)\,0.2*sin(2*PI*880*t)\,0):s=48000:d=10' \
  -vf 'drawbox=x=0:y=0:w=100:h=100:color=white:t=fill:enable=lt(mod(n\,24)\,1)' \
  -c:v ffv1 -c:a pcm_s16le
dest=silent.mp4
encode -f lavfi -i 'testsrc2=size=320x180:duration=2:rate=24' -c:v libx264
dest=variable.mkv
encode -f lavfi -i 'testsrc2=size=320x180:duration=2:rate=24' \
  -vf 'select=if(lt(t\,1)\,not(mod(n\,3))\,1)' -fps_mode vfr -c:v ffv1
printf 'corrupt' >corrupt.mp4
