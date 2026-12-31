#!/usr/bin/env bash
# Convert each size from the original. Encode the frame number in the top strip.
set -eu
out=$1
input=${2:?pass a native UHD video or --synthetic}
width=${3:-3840}
height=$((width*9/16))
stripe=$((height/15))
unit=$((width/20))
if [[ $input == --synthetic ]]; then
  source=(-f lavfi -i 'testsrc2=size=3840x2160:rate=30:duration=8')
  filter='hue=h=60*t'
else
  test -f "$input"
  size=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$input")
  if [[ $size != 3840,2160 ]]; then
    echo "Expected 3840x2160 footage, got $size" >&2
    exit 1
  fi
  source=(-ss "${4:-0}" -i "$input")
  filter='fps=30'
fi
filter+=",scale=$width:$height:flags=lanczos,setsar=1"
filter+=",drawbox=x=0:y=0:w=$width:h=$stripe:color=black:t=fill"
for i in 0 19; do
  filter+=",drawbox=x=$((unit*i)):y=0:w=$unit:h=$stripe:color=white:t=fill"
done
for bit in {0..7}; do
  test="bitand(n\,$((1<<bit)))"
  filter+=",drawbox=x=$((unit*(2+bit))):y=0:w=$unit:h=$stripe:color=white:t=fill:enable=$test"
  filter+=",drawbox=x=$((unit*(10+bit))):y=0:w=$unit:h=$stripe:color=white:t=fill:enable=not($test)"
done
ffmpeg -v error -nostdin -filter_threads 2 "${source[@]}" -map 0:v:0 -map_metadata -1 \
  -an -sn -dn -frames:v 240 -vf "$filter" -c:v libx264 -preset veryfast -crf 18 \
  -threads 6 -pix_fmt yuv420p "$out"
info=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height,nb_frames -of csv=p=0 "$out")
if [[ $info != "$width,$height,240" ]]; then
  echo "Expected $width,$height,240 (width,height,frames), got $info" >&2
  exit 1
fi
